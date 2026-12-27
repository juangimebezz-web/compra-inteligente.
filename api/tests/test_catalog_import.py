import base64
import io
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
import catalog_import


class CatalogImportTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "OAUTH_ADMIN_USERNAME": "catalog-admin",
            "OAUTH_ADMIN_PASSWORD": "test-only-password",
        }, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = catalog_app.app.test_client()
        self.auth_header = "Basic " + base64.b64encode(
            b"catalog-admin:test-only-password"
        ).decode("ascii")

    def _csv_upload(self, content):
        return {
            "file": (io.BytesIO(content.encode("utf-8")), "catalogo.csv")
        }

    def test_import_requires_admin_authentication(self):
        response = self.client.post(
            "/api/admin/catalog/import",
            data=self._csv_upload(
                "id,name,category,affiliate_url\n"
                "producto-1,Producto,Casa,https://meli.la/abc\n"
            ),
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 401)
        self.assertIn("WWW-Authenticate", response.headers)

    def test_import_upserts_valid_products_without_touching_local_products_file(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.__exit__.return_value = False
        csv_text = (
            "id,name,category,description,price,currency,image,affiliate_url,featured\n"
            "producto-1,Organizador,Cocina,Organizador práctico,12500,ARS,"
            "https://images.example.com/item.jpg,https://meli.la/abc123,false\n"
        )
        with patch.object(catalog_import.oauth, "_db", return_value=connection):
            response = self.client.post(
                "/api/admin/catalog/import",
                data=self._csv_upload(csv_text),
                headers={"Authorization": self.auth_header},
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["imported"], 1)
        self.assertEqual(connection.execute.call_count, 2)
        insert_sql = connection.execute.call_args_list[1].args[0]
        self.assertIn("ON CONFLICT (id) DO UPDATE", insert_sql)

    def test_import_rejects_non_mercadolibre_affiliate_url(self):
        connection = MagicMock()
        with patch.object(catalog_import.oauth, "_db", return_value=connection):
            response = self.client.post(
                "/api/admin/catalog/import",
                data=self._csv_upload(
                    "id,name,category,affiliate_url\n"
                    "producto-1,Producto,Casa,https://example.com/producto\n"
                ),
                headers={"Authorization": self.auth_header},
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 400)
        connection.execute.assert_not_called()

    def test_import_rejects_duplicate_ids_in_same_csv(self):
        connection = MagicMock()
        with patch.object(catalog_import.oauth, "_db", return_value=connection):
            response = self.client.post(
                "/api/admin/catalog/import",
                data=self._csv_upload(
                    "id,name,category,affiliate_url\n"
                    "producto-1,Producto uno,Casa,https://meli.la/abc\n"
                    "producto-1,Producto dos,Casa,https://meli.la/def\n"
                ),
                headers={"Authorization": self.auth_header},
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 400)
        connection.execute.assert_not_called()

    def test_public_catalog_endpoint_returns_imported_products(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.__exit__.return_value = False
        connection.execute.return_value.fetchall.return_value = [
            ("producto-1", "Organizador", "Cocina", "Descripción", 12500, "ARS",
             "https://images.example.com/item.jpg", "https://meli.la/abc123", False)
        ]
        with patch.object(catalog_import.oauth, "_db", return_value=connection):
            response = self.client.get("/api/catalog/products")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["count"], 1)
        self.assertEqual(response.get_json()["products"][0]["affiliateUrl"], "https://meli.la/abc123")


    def test_admin_session_login_sets_cookie_and_credentialed_cors(self):
        origin = "https://compra-inteligente-zy8p.onrender.com"
        response = self.client.post(
            "/api/admin/session/login",
            json={"username": "catalog-admin", "password": "test-only-password"},
            headers={"Origin": origin},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("Access-Control-Allow-Origin"), origin)
        self.assertEqual(response.headers.get("Access-Control-Allow-Credentials"), "true")
        self.assertIn("session=", response.headers.get("Set-Cookie", ""))
        self.assertIn("SameSite=None", response.headers.get("Set-Cookie", ""))

    def test_admin_session_rejects_untrusted_origin(self):
        response = self.client.post(
            "/api/admin/session/login",
            json={"username": "catalog-admin", "password": "test-only-password"},
            headers={"Origin": "https://sitio-no-autorizado.example"},
        )

        self.assertEqual(response.status_code, 403)
        self.assertNotIn("Access-Control-Allow-Origin", response.headers)

    def test_public_api_does_not_allow_credentials(self):
        origin = "https://compra-inteligente-zy8p.onrender.com"
        response = self.client.options(
            "/api/llos/chat",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )

        self.assertEqual(response.headers.get("Access-Control-Allow-Origin"), origin)
        self.assertNotIn("Access-Control-Allow-Credentials", response.headers)


    def test_admin_session_cookie_can_import_csv_from_allowed_origin(self):
        origin = "https://compra-inteligente-zy8p.onrender.com"
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.__exit__.return_value = False
        csv_text = (
            "id,name,category,description,price,currency,image,affiliate_url,featured\\n"
            "producto-sesion,Producto de sesión,Casa,Prueba,1000,ARS,,https://meli.la/sesion,false\\n"
        )
        with patch.dict(os.environ, {"CORS_ORIGIN": origin}), \\
             patch.object(catalog_import.oauth, "_db", return_value=connection):
            login = self.client.post(
                "/api/admin/session/login",
                json={"username": "catalog-admin", "password": "test-only-password"},
                headers={"Origin": origin},
                base_url="https://localhost",
            )
            self.assertEqual(login.status_code, 200)
            self.assertIn("session=", login.headers.get("Set-Cookie", ""))
            response = self.client.post(
                "/api/admin/catalog/import",
                data=self._csv_upload(csv_text),
                headers={"Origin": origin},
                content_type="multipart/form-data",
                base_url="https://localhost",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["imported"], 1)
        self.assertEqual(connection.execute.call_count, 2)



if __name__ == "__main__":
    unittest.main()
