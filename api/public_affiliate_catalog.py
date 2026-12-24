"""Lectura pública y de solo lectura del catálogo afiliado de CONEXIA."""
import json
from pathlib import Path
from urllib.parse import urlparse

from flask import Blueprint, jsonify


bp = Blueprint("public_affiliate_catalog", __name__)
_STATIC_PATH = Path(__file__).with_name("public_affiliate_catalog.json")
_ALLOWED_HOSTS = {"meli.la", "mercadolibre.com.ar", "www.mercadolibre.com.ar", "articulo.mercadolibre.com.ar"}


def _valid_affiliate_url(value):
    try:
        parsed = urlparse(str(value or ""))
        return (
            parsed.scheme == "https"
            and (parsed.hostname or "").lower() in _ALLOWED_HOSTS
            and not parsed.username
            and not parsed.password
            and parsed.port in (None, 443)
        )
    except ValueError:
        return False


def _clean_product(product):
    if not isinstance(product, dict):
        return None
    if not all(isinstance(product.get(key), str) and product[key].strip()
               for key in ("id", "name", "category")):
        return None
    if not _valid_affiliate_url(product.get("affiliateUrl")):
        return None
    price = product.get("price")
    if price is not None and (not isinstance(price, (int, float)) or isinstance(price, bool) or price < 0):
        price = None
    return {
        "id": product["id"][:80],
        "name": product["name"][:180],
        "category": product["category"][:80],
        "description": str(product.get("description") or "")[:2000],
        "price": price,
        "currency": str(product.get("currency") or "ARS")[:3],
        "image": str(product.get("image") or "")[:2000],
        "affiliateUrl": product["affiliateUrl"],
        "featured": bool(product.get("featured")),
        "source": "conexia_curated",
    }


@bp.get("/api/public/affiliate-products")
def public_affiliate_products():
    try:
        static_items = json.loads(_STATIC_PATH.read_text(encoding="utf-8"))
        products = [_clean_product(item) for item in static_items]
        products = [item for item in products if item]
    except (OSError, ValueError, TypeError):
        products = []

    return jsonify({"count": len(products), "products": products}), 200, {
        "Cache-Control": "public, max-age=60"
    }


def register_public_affiliate_catalog(app):
    app.register_blueprint(bp)
