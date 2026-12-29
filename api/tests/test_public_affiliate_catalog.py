import os
import sys
import unittest
from pathlib import Path

API_DIR = str(Path(__file__).resolve().parents[1])
if API_DIR not in sys.path:
    sys.path.insert(0, API_DIR)
os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-only-secret")

import app as catalog_app
import public_affiliate_catalog


class PublicAffiliateCatalogTests(unittest.TestCase):
    def setUp(self):
        self.client = catalog_app.app.test_client()

    def test_public_catalog_returns_only_valid_curated_affiliate_products(self):
        response = self.client.get("/api/public/affiliate-products")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertIsInstance(payload["products"], list)
        self.assertEqual(payload["count"], len(payload["products"]))
        self.assertTrue(all(
            item["source"] == "conexia_curated"
            and item["affiliateUrl"].startswith("https://meli.la/")
            for item in payload["products"]
        ))

    def test_public_catalog_rejects_non_affiliate_hosts(self):
        self.assertIsNone(public_affiliate_catalog._clean_product({
            "id": "fake", "name": "Falso", "category": "Prueba",
            "affiliateUrl": "https://example.com/not-affiliate"
        }))


if __name__ == "__main__":
    unittest.main()
