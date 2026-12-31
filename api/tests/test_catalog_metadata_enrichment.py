import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

API_DIR = str(Path(__file__).resolve().parents[1])
if API_DIR not in sys.path:
    sys.path.insert(0, API_DIR)

os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-only-secret")

from catalog_candidates import extract_product_metadata


class ProductMetadataEnrichmentTests(unittest.TestCase):
    def test_reads_category_breadcrumbs_brand_model_and_attributes(self):
        html = """
        <html><head>
        <script type="application/ld+json">
        {
          "@context": "https://schema.org",
          "@graph": [
            {
              "@type": "Product",
              "name": "Ventilador de pie de prueba",
              "brand": {"@type": "Brand", "name": "Marca Ejemplo"},
              "model": "VP-200",
              "sku": "SKU-123",
              "mpn": "MPN-456",
              "gtin13": "7791234567890",
              "description": "Ventilador de prueba con tres velocidades.",
              "additionalProperty": [
                {"@type": "PropertyValue", "name": "Potencia", "value": "90 W"},
                {"@type": "PropertyValue", "name": "Diámetro", "value": "20 pulgadas"}
              ],
              "offers": {"@type": "Offer", "price": "49999", "priceCurrency": "ARS"}
            },
            {
              "@type": "BreadcrumbList",
              "itemListElement": [
                {"@type": "ListItem", "position": 1, "item": {"name": "Hogar"}},
                {"@type": "ListItem", "position": 2, "item": {"name": "Climatización"}},
                {"@type": "ListItem", "position": 3, "item": {"name": "Ventiladores"}}
              ]
            }
          ]
        }
        </script>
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

        self.assertEqual(product["category"], "Ventiladores")
        self.assertEqual(product["category_path"], "Hogar > Climatización > Ventiladores")
        self.assertEqual(product["brand"], "Marca Ejemplo")
        self.assertEqual(product["model"], "VP-200")
        self.assertEqual(product["sku"], "SKU-123")
        self.assertEqual(product["mpn"], "MPN-456")
        self.assertEqual(product["gtin"], "7791234567890")
        self.assertEqual(product["description"], "Ventilador de prueba con tres velocidades.")
        self.assertEqual(
            product["attributes"],
            [
                {"name": "Potencia", "value": "90 W"},
                {"name": "Diámetro", "value": "20 pulgadas"},
            ],
        )
        self.assertEqual(str(product["price"]), "49999")


    def test_reports_when_mercado_libre_blocks_automated_access(self):
        import requests

        blocked = MagicMock()
        blocked.status_code = 403
        error = requests.HTTPError("403 Client Error", response=blocked)
        with patch("catalog_candidates.requests.get", side_effect=error):
            with self.assertRaisesRegex(ValueError, "HTTP 403"):
                extract_product_metadata("https://meli.la/example")



    def test_uses_official_api_when_product_page_returns_403(self):
        import requests

        redirect = MagicMock()
        redirect.status_code = 302
        redirect.headers = {"Location": "https://www.mercadolibre.com.ar/p/MLAU123456789"}
        blocked = MagicMock()
        blocked.status_code = 403
        blocked_error = requests.HTTPError("403 Client Error", response=blocked)

        user_product = MagicMock()
        user_product.status_code = 200
        user_product.json.return_value = {
            "id": "MLAU123456789",
            "name": "Taladro de prueba",
            "user_id": 123456,
            "attributes": [
                {"id": "BRAND", "values": [{"name": "Marca Ejemplo"}]},
                {"id": "MODEL", "values": [{"name": "T-100"}]},
            ],
        }
        search = MagicMock()
        search.status_code = 200
        search.json.return_value = {"results": ["MLA1234567890"]}
        item = MagicMock()
        item.status_code = 200
        item.json.return_value = {
            "id": "MLA1234567890",
            "title": "Taladro de prueba",
            "category_id": "MLA1234",
            "price": 45999,
            "currency_id": "ARS",
            "pictures": [{"secure_url": "https://http2.mlstatic.com/test.jpg"}],
            "attributes": [],
        }
        sale_price = MagicMock()
        sale_price.status_code = 200
        sale_price.json.return_value = {"amount": 45999, "currency_id": "ARS"}
        category = MagicMock()
        category.status_code = 200
        category.json.return_value = {"name": "Herramientas"}
        description = MagicMock()
        description.status_code = 200
        description.json.return_value = {"plain_text": "Taladro eléctrico de prueba."}

        with patch("catalog_candidates.oauth.get_access_token", return_value="test-token"), patch(
            "catalog_candidates.requests.get",
            side_effect=[
                redirect, blocked_error, user_product, search, item, category, description, sale_price,
            ],
        ) as mocked_get:
            product = extract_product_metadata("https://meli.la/example")

        self.assertEqual(product["id"], "MLAU123456789")
        self.assertEqual(product["name"], "Taladro de prueba")
        self.assertEqual(product["category"], "Herramientas")
        self.assertEqual(str(product["price"]), "45999")
        self.assertEqual(product["brand"], "Marca Ejemplo")
        self.assertEqual(product["model"], "T-100")
        self.assertEqual(product["description"], "Taladro eléctrico de prueba.")
        self.assertEqual(product["image"], "https://http2.mlstatic.com/test.jpg")
        self.assertEqual(mocked_get.call_count, 8)


    def test_rejects_a_direct_social_profile_url(self):
        with patch("catalog_candidates.requests.get") as mocked_get:
            with self.assertRaisesRegex(ValueError, "perfil social"):
                extract_product_metadata(
                    "https://www.mercadolibre.com.ar/social/gimenezjuan20220210103525"
                )
        mocked_get.assert_not_called()

    def test_rejects_a_short_link_that_redirects_to_a_social_profile(self):
        redirect = MagicMock()
        redirect.status_code = 302
        redirect.headers = {
            "Location": "https://www.mercadolibre.com.ar/social/gimenezjuan20220210103525"
        }
        redirect.close.return_value = None
        with patch("catalog_candidates.requests.get", return_value=redirect) as mocked_get:
            with self.assertRaisesRegex(ValueError, "redirige a un perfil social"):
                extract_product_metadata("https://meli.la/example")
        self.assertEqual(mocked_get.call_count, 1)

    def test_rejects_social_canonical_even_if_product_metadata_is_present(self):
        html = """
        <html><head>
        <link rel="canonical" href="https://www.mercadolibre.com.ar/social/gimenezjuan20220210103525">
        <script type="application/ld+json">
        {"@type":"Product","name":"Pistola de pintar Klugan 400W"}
        </script>
        </head></html>
        """
        page = MagicMock()
        page.status_code = 200
        page.url = "https://www.mercadolibre.com.ar/"
        page.text = html
        page.raise_for_status.return_value = None
        with patch("catalog_candidates.requests.get", return_value=page):
            with self.assertRaisesRegex(ValueError, "perfil social"):
                extract_product_metadata("https://meli.la/example")

    def test_uses_argentine_browser_headers_to_resolve_short_links(self):
        redirect = MagicMock()
        redirect.status_code = 302
        redirect.headers = {
            "Location": "https://www.mercadolibre.com.ar/p/MLA123456789"
        }
        redirect.close.return_value = None
        page = MagicMock()
        page.status_code = 200
        page.url = "https://www.mercadolibre.com.ar/p/MLA123456789"
        page.headers = {}
        page.text = """
        <html><head>
        <script type="application/ld+json">
        {"@type":"Product","name":"Espejo LED de prueba",
         "offers":{"price":"66929.03","priceCurrency":"ARS"}}
        </script>
        </head></html>
        """
        page.raise_for_status.return_value = None

        with patch(
            "catalog_candidates.requests.get",
            side_effect=[redirect, page],
        ) as mocked_get:
            product = extract_product_metadata("https://meli.la/example")

        headers = mocked_get.call_args_list[0].kwargs["headers"]
        self.assertIn("Chrome/", headers["User-Agent"])
        self.assertIn("es-AR", headers["Accept-Language"])
        self.assertEqual(product["id"], "MLA123456789")
        self.assertEqual(product["name"], "Espejo LED de prueba")
        self.assertEqual(str(product["price"]), "66929.03")


if __name__ == "__main__":
    unittest.main()
