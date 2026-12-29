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



if __name__ == "__main__":
    unittest.main()
