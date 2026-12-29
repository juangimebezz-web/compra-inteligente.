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


class LlosAdminBridgeTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"CONEXIA_LLOS_TOKEN": "bridge-test-token"}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = catalog_app.app.test_client()
        self.headers = {"Authorization": "Bearer bridge-test-token"}

    def test_bridge_requires_private_token(self):
        response = self.client.post("/api/llos/admin/action", json={"action": "list"})
        self.assertEqual(response.status_code, 401)

    def test_bridge_rejects_unknown_action(self):
        response = self.client.post("/api/llos/admin/action", json={"action": "delete"}, headers=self.headers)
        self.assertEqual(response.status_code, 400)

    def test_preview_returns_metadata_without_database_write(self):
        product = {"id": "MLA123456789", "name": "Producto", "category": "Hogar", "price": 1200}
        with patch("llos_admin_bridge.candidates.extract_product_metadata", return_value=product), \
             patch("llos_admin_bridge.oauth._db") as db:
            response = self.client.post("/api/llos/admin/action",
                json={"action": "preview", "url": "https://www.mercadolibre.com.ar/p/MLA123456789"},
                headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["preview"], product)
        db.assert_not_called()

    def test_save_stores_candidate_but_does_not_publish(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.__exit__.return_value = False
        cursor = MagicMock()
        cursor.fetchone.return_value = ("MLA123456789",)
        connection.execute.return_value = cursor
        candidate = {"id":"MLA123456789","name":"Producto","category":"Hogar",
            "description":"Ficha","price":"1200","currency":"ARS",
            "image":"","source_url":"https://www.mercadolibre.com.ar/p/MLA123456789"}
        with patch("llos_admin_bridge.oauth._db", return_value=connection):
            response = self.client.post("/api/llos/admin/action",
                json={"action":"save","candidate":candidate}, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        statements = [call.args[0] for call in connection.execute.call_args_list]
        self.assertTrue(any("INSERT INTO catalog_candidates" in sql for sql in statements))
        self.assertFalse(any("INSERT INTO catalog_products" in sql for sql in statements))

    def test_publish_requires_a_valid_affiliate_link(self):
        response = self.client.post("/api/llos/admin/action",
            json={"action":"publish","id":"MLA123456789","affiliate_url":"https://example.com/item"},
            headers=self.headers)
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
