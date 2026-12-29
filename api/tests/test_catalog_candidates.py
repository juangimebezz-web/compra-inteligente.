import base64
import os
import sys
import unittest
from decimal import Decimal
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
            "CORS_ORIGIN": "https://compra-inteligente-zy8p.onrender.com/",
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

    def test_cookie_session_allows_candidate_list_without_origin_header(self):
        with self.client.session_transaction() as sess:
            sess["admin_authenticated"] = True
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.__exit__.return_value = False
        connection.execute.return_value.fetchall.return_value = []
        with patch("catalog_candidates.oauth._db", return_value=connection):
            response = self.client.get("/api/admin/candidates")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["count"], 0)

    def test_cookie_session_rejects_candidate_mutation_from_untrusted_origin(self):
        with self.client.session_transaction() as sess:
            sess["admin_authenticated"] = True
        response = self.client.post(
            "/api/admin/candidates",
            json={"candidates": [self.candidate()]},
            headers={"Origin": "https://sitio-no-autorizado.example"},
        )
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

    def test_update_pending_candidate_category_and_price(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.__exit__.return_value = False
        connection.execute.return_value.fetchone.return_value = ("MLA123456789",)
        with patch("catalog_candidates.oauth._db", return_value=connection):
            response = self.client.patch(
                "/api/admin/candidates/MLA123456789",
                json={"category": "Herramientas", "price": "$ 8.879"},
                headers={"Authorization": self.auth},
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn("UPDATE catalog_candidates", connection.execute.call_args.args[0])
        self.assertEqual(connection.execute.call_args.args[1], ("Herramientas", Decimal("8879"), "MLA123456789"))

    def test_update_candidate_requires_category(self):
        response = self.client.patch(
            "/api/admin/candidates/MLA123456789",
            json={"category": "", "price": "8879"},
            headers={"Authorization": self.auth},
        )
        self.assertEqual(response.status_code, 400)

    def test_publish_creates_catalog_table_and_does_not_overwrite_existing_products(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.__exit__.return_value = False
        select_cursor = MagicMock()
        select_cursor.fetchone.return_value = (
            "MLA123456789", "Producto de prueba", "Hogar", "Ficha de prueba",
            12999, "ARS", "https://images.example.com/product.jpg"
        )
        insert_cursor = MagicMock()
        insert_cursor.rowcount = 1
        connection.execute.side_effect = [MagicMock(), MagicMock(), select_cursor, insert_cursor, MagicMock()]
        with patch("catalog_candidates.oauth._db", return_value=connection):
            response = self.client.post(
                "/api/admin/candidates/MLA123456789/publish",
                json={"affiliate_url": "https://meli.la/abc123"},
                headers={"Authorization": self.auth},
            )
        self.assertEqual(response.status_code, 200)
        sql_calls = [call.args[0] for call in connection.execute.call_args_list]
        self.assertTrue(any("CREATE TABLE IF NOT EXISTS catalog_products" in sql for sql in sql_calls))
        self.assertTrue(any("ON CONFLICT (id) DO NOTHING" in sql for sql in sql_calls))

    def test_publish_refuses_to_overwrite_an_existing_catalog_product(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.__exit__.return_value = False
        select_cursor = MagicMock()
        select_cursor.fetchone.return_value = (
            "MLA123456789", "Producto de prueba", "Hogar", "Ficha de prueba",
            12999, "ARS", "https://images.example.com/product.jpg"
        )
        insert_cursor = MagicMock()
        insert_cursor.rowcount = 0
        connection.execute.side_effect = [MagicMock(), MagicMock(), select_cursor, insert_cursor]
        with patch("catalog_candidates.oauth._db", return_value=connection):
            response = self.client.post(
                "/api/admin/candidates/MLA123456789/publish",
                json={"affiliate_url": "https://meli.la/abc123"},
                headers={"Authorization": self.auth},
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn("No se modificó", response.get_json()["error"])
        self.assertEqual(connection.execute.call_count, 4)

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



    def test_preview_link_returns_metadata_without_writing_to_database(self):
        html = """
        <html><head>
        <meta property="og:title" content="Producto de prueba | Mercado Libre">
        <meta property="og:image" content="https://http2.mlstatic.com/foto.webp">
        <meta property="og:description" content="Descripción original">
        <meta property="product:price:amount" content="12999.50">
        <meta property="product:price:currency" content="ARS">
        <link rel="canonical" href="https://www.mercadolibre.com.ar/p/MLA123456789">
        </head></html>
        """
        response_page = MagicMock()
        response_page.url = "https://www.mercadolibre.com.ar/p/MLA123456789"
        response_page.text = html
        response_page.raise_for_status.return_value = None
        response_page.status_code = 200
        response_page.headers = {}
        response_page.close = MagicMock()
        with patch("catalog_candidates.requests.get", return_value=response_page) as get_page, patch("catalog_candidates.oauth._db") as db:
            response = self.client.post(
                "/api/admin/candidates/preview-link",
                json={"url": "https://www.mercadolibre.com.ar/p/MLA123456789"},
                headers={"Authorization": self.auth},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["preview"]["id"], "MLA123456789")
        self.assertEqual(response.get_json()["preview"]["name"], "Producto de prueba")
        db.assert_not_called()
        get_page.assert_called_once()

    def test_import_link_extracts_metadata_and_saves_pending_candidate(self):
        html = """
        <html><head>
        <meta property="og:title" content="Producto de prueba | Mercado Libre">
        <meta property="og:image" content="https://http2.mlstatic.com/foto.webp">
        <meta property="og:description" content="Descripción original">
        <meta property="product:price:amount" content="12999.50">
        <meta property="product:price:currency" content="ARS">
        <link rel="canonical" href="https://www.mercadolibre.com.ar/p/MLA123456789">
        </head><body></body></html>
        """
        response_page = MagicMock()
        response_page.url = "https://www.mercadolibre.com.ar/p/MLA123456789"
        response_page.text = html
        response_page.raise_for_status.return_value = None
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.__exit__.return_value = False
        connection.execute.return_value.fetchone.return_value = ("MLA123456789",)
        with patch("catalog_candidates.requests.get", return_value=response_page) as get_page, patch("catalog_candidates.oauth._db", return_value=connection):
            response = self.client.post(
                "/api/admin/candidates/import-link",
                json={"url": "https://www.mercadolibre.com.ar/p/MLA123456789"},
                headers={"Authorization": self.auth},
            )
        self.assertEqual(response.status_code, 200)
        candidate = response.get_json()["candidate"]
        self.assertEqual(candidate["id"], "MLA123456789")
        self.assertEqual(candidate["name"], "Producto de prueba")
        self.assertEqual(candidate["price"], "12999.50")
        self.assertEqual(candidate["image"], "https://http2.mlstatic.com/foto.webp")
        self.assertIn("INSERT INTO catalog_candidates", connection.execute.call_args.args[0])
        get_page.assert_called_once()

    def test_import_link_reads_jsonld_and_removes_price_from_title(self):
        html = """
        <html><head>
        <meta property="og:title" content="Set De Herramientas Juego De Tubos Llaves Y Puntas 46 Piezas Verde - $ 8.879">
        <script type="application/ld+json">
        {"@context":"https://schema.org","@type":"Product",
         "name":"Set De Herramientas Juego De Tubos Llaves Y Puntas 46 Piezas Verde",
         "category":"Herramientas",
         "image":"https://http2.mlstatic.com/set.webp",
         "offers":{"@type":"Offer","price":"8879","priceCurrency":"ARS"}}
        </script>
        <link rel="canonical" href="https://www.mercadolibre.com.ar/p/MLA123456789">
        </head></html>
        """
        response_page = MagicMock()
        response_page.url = "https://www.mercadolibre.com.ar/social/example"
        response_page.text = html
        response_page.raise_for_status.return_value = None
        with patch("catalog_candidates.requests.get", return_value=response_page):
            from catalog_candidates import extract_product_metadata
            product = extract_product_metadata("https://meli.la/example")
        self.assertEqual(product["name"], "Set De Herramientas Juego De Tubos Llaves Y Puntas 46 Piezas Verde")
        self.assertEqual(product["category"], "Herramientas")
        self.assertEqual(product["price"], Decimal("8879"))
        self.assertEqual(product["image"], "https://http2.mlstatic.com/set.webp")
        self.assertEqual(product["source_url"], "https://meli.la/example")

    def test_parse_market_price_handles_argentine_thousands_and_decimals(self):
        from catalog_candidates import parse_market_price
        self.assertEqual(parse_market_price("$ 8.879"), Decimal("8879"))
        self.assertEqual(parse_market_price("$ 8.879,50"), Decimal("8879.50"))
        self.assertEqual(parse_market_price("12999.50"), Decimal("12999.50"))
        self.assertEqual(parse_market_price("1.234.567"), Decimal("1234567"))
        self.assertIsNone(parse_market_price("precio no disponible"))


    def test_extracts_price_from_explicit_mercadolibre_description_fallback(self):
        from catalog_candidates import extract_product_metadata
        html = """
        <html><head>
        <meta property="og:title" content="Juego Caja Herramientas Lusqtoff SHL150-9 | Mercado Libre">
        <meta property="og:description" content="¡Mirá lo que encontré! Juego Caja Herramientas Lusqtoff SHL150-9 - $ 260.999 en Mercado Libre.">
        <link rel="canonical" href="https://www.mercadolibre.com.ar/p/MLA123456789">
        </head></html>
        """
        page = MagicMock()
        page.status_code = 200
        page.url = "https://www.mercadolibre.com.ar/p/MLA123456789"
        page.headers = {}
        page.text = html
        page.raise_for_status.return_value = None
        with patch("catalog_candidates.requests.get", return_value=page):
            product = extract_product_metadata("https://meli.la/example")
        self.assertEqual(product["price"], Decimal("260999"))
        self.assertEqual(product["currency"], "ARS")

    def test_does_not_infer_price_from_unstructured_description(self):
        from catalog_candidates import extract_product_metadata
        html = """
        <html><head>
        <meta property="og:title" content="Producto de prueba | Mercado Libre">
        <meta property="og:description" content="Oferta anterior $ 260.999, consultá disponibilidad.">
        <link rel="canonical" href="https://www.mercadolibre.com.ar/p/MLA123456789">
        </head></html>
        """
        page = MagicMock()
        page.status_code = 200
        page.url = "https://www.mercadolibre.com.ar/p/MLA123456789"
        page.headers = {}
        page.text = html
        page.raise_for_status.return_value = None
        with patch("catalog_candidates.requests.get", return_value=page):
            product = extract_product_metadata("https://meli.la/example")
        self.assertIsNone(product["price"])


    def test_product_redirect_is_validated_before_following(self):
        from catalog_candidates import extract_product_metadata
        redirect = MagicMock()
        redirect.status_code = 302
        redirect.headers = {"Location": "https://example.com/collect"}
        redirect.close = MagicMock()
        with patch("catalog_candidates.requests.get", return_value=redirect) as get_page:
            with self.assertRaisesRegex(ValueError, "dominios de Mercado Libre"):
                extract_product_metadata("https://meli.la/example")
        get_page.assert_called_once_with(
            "https://meli.la/example",
            headers=__import__("catalog_candidates").PRODUCT_HEADERS,
            timeout=15,
            allow_redirects=False,
        )
        redirect.close.assert_called_once()

    def test_product_redirect_allows_valid_mercadolibre_destination(self):
        from catalog_candidates import extract_product_metadata
        redirect = MagicMock()
        redirect.status_code = 302
        redirect.headers = {"Location": "https://www.mercadolibre.com.ar/p/MLA123456789"}
        redirect.close = MagicMock()
        page = MagicMock()
        page.status_code = 200
        page.url = "https://www.mercadolibre.com.ar/p/MLA123456789"
        page.headers = {}
        page.text = '<html><head><meta property="og:title" content="Producto válido"></head></html>'
        page.raise_for_status.return_value = None
        page.close = MagicMock()
        with patch("catalog_candidates.requests.get", side_effect=[redirect, page]) as get_page:
            product = extract_product_metadata("https://meli.la/example")
        self.assertEqual(product["id"], "MLA123456789")
        self.assertEqual(get_page.call_count, 2)
        self.assertTrue(all(call.kwargs["allow_redirects"] is False for call in get_page.call_args_list))
        redirect.close.assert_called_once()
        page.close.assert_called_once()

    def test_product_redirect_limit_is_enforced(self):
        from catalog_candidates import extract_product_metadata
        redirects = []
        for _ in range(6):
            item = MagicMock()
            item.status_code = 302
            item.headers = {"Location": "https://meli.la/next"}
            item.close = MagicMock()
            redirects.append(item)
        with patch("catalog_candidates.requests.get", side_effect=redirects) as get_page:
            with self.assertRaisesRegex(ValueError, "demasiadas redirecciones"):
                extract_product_metadata("https://meli.la/example")
        self.assertEqual(get_page.call_count, 6)
        self.assertTrue(all(item.close.call_count == 1 for item in redirects))

    def test_import_link_rejects_non_mercadolibre_hosts(self):
        response = self.client.post(
            "/api/admin/candidates/import-link",
            json={"url": "https://example.com/product"},
            headers={"Authorization": self.auth},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Mercado Libre", response.get_json()["error"])

if __name__ == "__main__":
    unittest.main()
