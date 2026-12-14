import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

API_DIR = str(Path(__file__).resolve().parents[1])
if API_DIR not in sys.path:
    sys.path.insert(0, API_DIR)
os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-only-secret")

import app as catalog_app


class CatalogSearchAuthorizationTests(unittest.TestCase):
    def setUp(self):
        catalog_app._cache.clear()
        self.client = catalog_app.app.test_client()

    @patch.object(catalog_app, "get_access_token", return_value="test-access-token")
    @patch.object(catalog_app.requests, "get")
    def test_search_sends_oauth_bearer_token(self, mock_get, mock_access_token):
        upstream = MagicMock()
        upstream.json.return_value = {"results": [], "paging": {"total": 0}}
        mock_get.return_value = upstream

        response = self.client.get("/api/catalog/search?q=ventilador")

        self.assertEqual(response.status_code, 200)
        mock_access_token.assert_called_once_with()
        self.assertEqual(
            mock_get.call_args.kwargs["headers"]["Authorization"],
            "Bearer test-access-token",
        )

    @patch.object(catalog_app, "get_access_token", side_effect=RuntimeError("not connected"))
    @patch.object(catalog_app.requests, "get")
    def test_search_returns_service_unavailable_without_oauth(self, mock_get, mock_access_token):
        response = self.client.get("/api/catalog/search?q=ventilador")

        self.assertEqual(response.status_code, 503)
        mock_access_token.assert_called_once_with()
        mock_get.assert_not_called()


    @patch.object(catalog_app, "get_access_token", side_effect=RuntimeError("not connected"))
    def test_cached_results_are_not_returned_without_valid_oauth(self, mock_access_token):
        catalog_app._cache[("ventilador", 30, 0, "")] = {
            "time": __import__("time").time(),
            "data": {"results": [{"id": "cached-private-result"}]},
        }

        response = self.client.get("/api/catalog/search?q=ventilador")

        self.assertEqual(response.status_code, 503)
        self.assertNotIn("cached-private-result", response.get_data(as_text=True))
        mock_access_token.assert_called_once_with()

    @patch.object(catalog_app, "get_access_token", side_effect=["old-access", "new-access"])
    @patch.object(catalog_app.requests, "get")
    def test_search_refreshes_once_after_upstream_401(self, mock_get, mock_access_token):
        unauthorized = MagicMock()
        unauthorized.status_code = 401
        successful = MagicMock()
        successful.status_code = 200
        successful.json.return_value = {"results": [], "paging": {"total": 0}}
        mock_get.side_effect = [unauthorized, successful]

        response = self.client.get("/api/catalog/search?q=taladro")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(mock_get.call_count, 2)
        self.assertEqual(mock_get.call_args_list[0].kwargs["headers"]["Authorization"], "Bearer old-access")
        self.assertEqual(mock_get.call_args_list[1].kwargs["headers"]["Authorization"], "Bearer new-access")
        mock_access_token.assert_any_call()
        mock_access_token.assert_any_call(force_refresh=True, rejected_access_token="old-access")
        self.assertEqual(mock_access_token.call_count, 2)


if __name__ == "__main__":
    unittest.main()
