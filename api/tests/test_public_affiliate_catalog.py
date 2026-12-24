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
import public_affiliate_catalog


class PublicAffiliateCatalogTests(unittest.TestCase):
    def setUp(self):
        self.client = catalog_app.app.test_client()

    def test_public_catalog_returns_curated_affiliate_products_without_database(self):
        with patch.object(public_affiliate_catalog.oauth, "_db", side_effect=RuntimeError("DB offline")):
            response = self.client.get("/api/public/affiliate-products")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertGreaterEqual(payload["count"], 8)
        self.assertTrue(all(item["affiliateUrl"].startswith("https://meli.la/") for item in payload["products"]))

    def test_public_catalog_includes_read_only_imported_products(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.__exit__.return_value = False
        connection.execute.return_value.fetchone.return_value = ["catalog_products"]
        connection.execute.return_value.fetchall.return_value = [
            ("producto-extra", "Organizador", "Cocina", "Descripción", 12500, "ARS",
             "https://images.example.com/item.jpg", "https://meli.la/abc123", False)
        ]
        with patch.object(public_affiliate_catalog.oauth, "_db", return_value=connection):
            response = self.client.get("/api/public/affiliate-products")

        self.assertEqual(response.status_code, 200)
        products = response.get_json()["products"]
        imported = next(item for item in products if item["id"] == "producto-extra")
        self.assertEqual(imported["source"], "conexia_imported")
        self.assertEqual(connection.execute.call_count, 2)
        self.assertIn("SELECT", connection.execute.call_args.args[0].upper())

    def test_public_catalog_rejects_non_affiliate_hosts(self):
        self.assertIsNone(public_affiliate_catalog._clean_product({
            "id": "fake", "name": "Falso", "category": "Prueba",
            "affiliateUrl": "https://example.com/not-affiliate"
        }))


if __name__ == "__main__":
    unittest.main()
