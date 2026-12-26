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
import visitor_tracking


class VisitorTrackingTests(unittest.TestCase):
    def setUp(self):
        self.client = catalog_app.app.test_client()
        self.payload = {
            "session_id": "12345678-1234-1234-1234-123456789abc",
            "event_type": "page_view",
            "page_path": "/",
            "consent": True,
        }

    def test_tracking_requires_explicit_consent(self):
        payload = dict(self.payload)
        payload.pop("consent")
        response = self.client.post("/api/visits", json=payload)
        self.assertEqual(response.status_code, 403)

    def test_tracking_rejects_unknown_event(self):
        payload = dict(self.payload, event_type="send_private_message")
        response = self.client.post("/api/visits", json=payload)
        self.assertEqual(response.status_code, 400)

    def test_tracking_rate_limit_returns_429_without_database_write(self):
        with patch.object(visitor_tracking, "_rate_limited", return_value=30), \
             patch.object(visitor_tracking.oauth, "_db") as db:
            response = self.client.post("/api/visits", json=self.payload)
        self.assertEqual(response.status_code, 429)
        db.assert_not_called()
        self.assertEqual(response.headers.get("Retry-After"), "30")

    def test_consented_event_is_inserted(self):
        connection = MagicMock()
        db_context = MagicMock()
        db_context.__enter__.return_value = connection
        with patch.object(visitor_tracking, "_rate_limited", return_value=0), \
             patch.object(visitor_tracking, "_ensure_visit_table"), \
             patch.object(visitor_tracking.oauth, "_db", return_value=db_context):
            response = self.client.post("/api/visits", json=self.payload)
        self.assertEqual(response.status_code, 201)
        statements = [str(call.args[0]) for call in connection.execute.call_args_list]
        self.assertTrue(any("INSERT INTO conexia_visit_events" in sql for sql in statements))
        self.assertTrue(any(
            "DELETE FROM conexia_visit_events" in sql and "INTERVAL '30 days'" in sql
            for sql in statements
        ))


if __name__ == "__main__":
    unittest.main()
