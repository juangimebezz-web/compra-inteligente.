import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

API_DIR = str(Path(__file__).resolve().parents[1])
if API_DIR not in sys.path:
    sys.path.insert(0, API_DIR)
os.environ.setdefault("FLASK_SECRET_KEY", "test-session-secret")

from flask import Flask
import mercadolibre_oauth as oauth


class OAuthRouteSecurityTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "FLASK_SECRET_KEY": "test-session-secret",
            "OAUTH_ADMIN_USERNAME": "admin",
            "OAUTH_ADMIN_PASSWORD": "test-password",
            "ML_APP_ID": "test-app-id",
            "ML_CLIENT_SECRET": "test-client-secret",
            "ML_REDIRECT_URI": "https://example.test/oauth/mercadolibre/callback",
        }, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.app = Flask(__name__)
        oauth.register_oauth_routes(self.app)
        self.client = self.app.test_client()
        self.client.environ_base["wsgi.url_scheme"] = "https"

    def test_start_requires_admin_authentication(self):
        response = self.client.get("/oauth/mercadolibre/start")
        self.assertEqual(response.status_code, 401)
        self.assertIn("WWW-Authenticate", response.headers)

    def test_missing_admin_configuration_fails_closed_with_503(self):
        with patch.dict(os.environ, {"OAUTH_ADMIN_USERNAME": "", "OAUTH_ADMIN_PASSWORD": ""}):
            response = self.client.get("/oauth/mercadolibre/status")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("password", response.get_data(as_text=True).lower())

    def test_start_uses_pkce_s256_and_sets_secure_cookie(self):
        response = self.client.get(
            "/oauth/mercadolibre/start",
            headers={"Authorization": "Basic YWRtaW46dGVzdC1wYXNzd29yZA=="},
        )
        self.assertEqual(response.status_code, 302)
        params = parse_qs(urlparse(response.location).query)
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertEqual(params["scope"], ["offline_access read"])
        cookie = response.headers.get("Set-Cookie", "")
        self.assertIn("Secure", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=None", cookie)

    def _seed_session(self):
        with self.client.session_transaction() as sess:
            sess["ml_oauth_state"] = "valid-state"
            sess["ml_pkce_verifier"] = "pkce-verifier"

    def test_callback_rejects_wrong_state_without_token_exchange(self):
        self._seed_session()
        with patch.object(oauth.requests, "post") as post:
            response = self.client.get("/oauth/mercadolibre/callback?state=wrong&code=one-time-code")
        self.assertEqual(response.status_code, 400)
        post.assert_not_called()

    def test_callback_rejects_provider_error_after_state_validation(self):
        self._seed_session()
        with patch.object(oauth.requests, "post") as post:
            response = self.client.get("/oauth/mercadolibre/callback?state=valid-state&error=access_denied")
        self.assertEqual(response.status_code, 400)
        post.assert_not_called()

    def test_callback_requires_authorization_code(self):
        self._seed_session()
        with patch.object(oauth.requests, "post") as post:
            response = self.client.get("/oauth/mercadolibre/callback?state=valid-state")
        self.assertEqual(response.status_code, 400)
        post.assert_not_called()

    def test_callback_sends_pkce_verifier_and_never_returns_tokens(self):
        self._seed_session()
        upstream = MagicMock()
        upstream.json.return_value = {
            "access_token": "never-return-this-access",
            "refresh_token": "never-return-this-refresh",
            "expires_in": 21600,
        }
        with (
            patch.object(oauth.requests, "post", return_value=upstream) as post,
            patch.object(oauth, "_save_tokens") as save,
        ):
            response = self.client.get("/oauth/mercadolibre/callback?state=valid-state&code=one-time-code")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(post.call_args.kwargs["data"]["code_verifier"], "pkce-verifier")
        save.assert_called_once_with(upstream.json.return_value)
        body = response.get_data(as_text=True)
        self.assertNotIn("never-return-this-access", body)
        self.assertNotIn("never-return-this-refresh", body)
        self.assertEqual(response.headers["Cache-Control"], "no-store")


if __name__ == "__main__":
    unittest.main()
