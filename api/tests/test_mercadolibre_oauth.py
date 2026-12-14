import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from api import mercadolibre_oauth as oauth


class MercadoLibreTokenTests(unittest.TestCase):
    def setUp(self):
        self.connection = MagicMock()
        self.db_context = MagicMock()
        self.db_context.__enter__.return_value = self.connection
        self.db_context.__exit__.return_value = False
        self.connection.execute.return_value.fetchone.return_value = (
            "encrypted-access",
            "encrypted-refresh",
            datetime.now(timezone.utc) + timedelta(hours=1),
        )

    def test_returns_current_token_without_refresh_when_not_near_expiry(self):
        with (
            patch.object(oauth, "_db", return_value=self.db_context),
            patch.object(oauth, "_ensure_table"),
            patch.object(oauth, "_decrypt", return_value="current-access"),
            patch.object(oauth.requests, "post") as post,
        ):
            token = oauth.get_access_token()

        self.assertEqual(token, "current-access")
        post.assert_not_called()

    def test_refreshes_near_expiry_and_persists_both_rotated_tokens(self):
        self.connection.execute.return_value.fetchone.return_value = (
            "encrypted-access",
            "encrypted-refresh",
            datetime.now(timezone.utc) + timedelta(seconds=30),
        )
        response = MagicMock()
        response.json.return_value = {
            "access_token": "new-access",
            "refresh_token": "new-refresh",
            "expires_in": 21600,
            "token_type": "bearer",
            "scope": "offline_access read",
            "user_id": 123,
        }

        with (
            patch.dict("os.environ", {"ML_APP_ID": "app", "ML_CLIENT_SECRET": "secret"}),
            patch.object(oauth, "_db", return_value=self.db_context),
            patch.object(oauth, "_ensure_table"),
            patch.object(oauth, "_decrypt", return_value="old-refresh"),
            patch.object(oauth, "_encrypt", side_effect=lambda value: f"enc:{value}"),
            patch.object(oauth.requests, "post", return_value=response) as post,
        ):
            token = oauth.get_access_token()

        self.assertEqual(token, "new-access")
        self.assertEqual(post.call_args.kwargs["data"]["refresh_token"], "old-refresh")
        update_call = self.connection.execute.call_args_list[-1]
        self.assertIn("UPDATE mercadolibre_oauth_tokens", update_call.args[0])
        self.assertEqual(update_call.args[1][0], "enc:new-access")
        self.assertEqual(update_call.args[1][1], "enc:new-refresh")

    def test_explicit_refresh_rotates_even_when_current_token_is_valid(self):
        response = MagicMock()
        response.json.return_value = {
            "access_token": "rotated-access",
            "refresh_token": "rotated-refresh",
            "expires_in": 21600,
        }

        with (
            patch.dict("os.environ", {"ML_APP_ID": "app", "ML_CLIENT_SECRET": "secret"}),
            patch.object(oauth, "_db", return_value=self.db_context),
            patch.object(oauth, "_ensure_table"),
            patch.object(oauth, "_decrypt", return_value="old-refresh"),
            patch.object(oauth, "_encrypt", side_effect=lambda value: f"enc:{value}"),
            patch.object(oauth.requests, "post", return_value=response) as post,
        ):
            token = oauth.refresh_access_token()

        self.assertEqual(token, "rotated-access")
        post.assert_called_once()


    def test_force_refresh_reuses_token_rotated_by_another_request(self):
        self.connection.execute.return_value.fetchone.return_value = (
            "encrypted-current-access",
            "encrypted-current-refresh",
            datetime.now(timezone.utc) + timedelta(hours=1),
        )

        with (
            patch.object(oauth, "_db", return_value=self.db_context),
            patch.object(oauth, "_ensure_table"),
            patch.object(oauth, "_decrypt", side_effect=["current-access", "current-refresh"]),
            patch.object(oauth.requests, "post") as post,
        ):
            token = oauth.get_access_token(
                force_refresh=True,
                rejected_access_token="already-rejected-old-access",
            )

        self.assertEqual(token, "current-access")
        post.assert_not_called()

    def test_missing_connection_does_not_attempt_refresh(self):
        self.connection.execute.return_value.fetchone.return_value = None

        with (
            patch.object(oauth, "_db", return_value=self.db_context),
            patch.object(oauth, "_ensure_table"),
            patch.object(oauth.requests, "post") as post,
        ):
            with self.assertRaisesRegex(RuntimeError, "todavía no está conectada"):
                oauth.get_access_token()

        post.assert_not_called()

    def test_rejects_incomplete_token_payload(self):
        with self.assertRaises(ValueError):
            oauth._validated_token_payload({"access_token": "only-access"})


if __name__ == "__main__":
    unittest.main()
