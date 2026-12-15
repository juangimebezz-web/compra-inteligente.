import base64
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


class CandidateRoutesTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "OAUTH_ADMIN_USERNAME": "catalog-admin",
            "OAUTH_ADMIN_PASSWORD": "test-only-password",
        }, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = catalog_app.app.test_client()
        self.auth = "Basic " + base64.b64encode(
            b"catalog-admin:test-only-password"
        ).decode("ascii")

    def candidate(self):
        return {
            "id": "MLA123456789",
            "name": "Producto de prueba",
            "category": "Hogar",
            "description": "Ficha de prueba",
            "price": "12999",
            "currency": "ARS",
            "image": "https://images.example.com/product.jpg",
            "source_url": "https://www.mercadolibre.com.ar/item",
        }

    def test_candidates_require_admin_authentication(self):
        response = self.client.get("/api/admin/candidates")
        self.assertEqual(response.status_code, 401)

    def test_save_candidate_does_not_publish_it(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.__exit__.return_value = False
        with patch("catalog_candidates.oauth._db", return_value=connection):
            response = self.client.post(
                "/api/admin/candidates",
                json={"candidates": [self.candidate()]},
                headers={"Authorization": self.auth},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["saved"], 1)
        sql = connection.execute.call_args.args[0]
        self.assertIn("catalog_candidates", sql)
        self.assertNotIn("INSERT INTO catalog_products", sql)

    def test_candidate_batch_is_limited_to_1000(self):
        response = self.client.post(
            "/api/admin/candidates",
            json={"candidates": [self.candidate()] * 1001},
            headers={"Authorization": self.auth},
        )
        self.assertEqual(response.status_code, 400)

    def test_publish_requires_mercadolibre_affiliate_domain(self):
        response = self.client.post(
            "/api/admin/candidates/MLA123456789/publish",
            json={"affiliate_url": "https://example.com/not-affiliate"},
            headers={"Authorization": self.auth},
        )
        self.assertEqual(response.status_code, 400)

    def test_publish_requires_explicit_affiliate_link(self):
        response = self.client.post(
            "/api/admin/candidates/MLA123456789/publish",
            json={},
            headers={"Authorization": self.auth},
        )
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
