"""Lectura pública y de solo lectura del catálogo afiliado de CONEXIA."""
import json
from pathlib import Path
from urllib.parse import urlparse

from flask import Blueprint, jsonify

import mercadolibre_oauth as oauth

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

    # Los productos importados se leen sin alterar datos. Si la DB no está disponible,
    # el catálogo curado estático sigue respondiendo.
    try:
        with oauth._db() as conn:
            table_exists = conn.execute(
                "SELECT to_regclass('public.catalog_products')"
            ).fetchone()
            rows = []
            if table_exists and table_exists[0]:
                rows = conn.execute("""
                    SELECT id, name, category, description, price, currency,
                           image_url, affiliate_url, featured
                    FROM catalog_products
                    ORDER BY featured DESC, updated_at DESC, name ASC
                    LIMIT 1000
                """).fetchall()
        known_ids = {item["id"] for item in products}
        for row in rows:
            item = _clean_product({
                "id": row[0], "name": row[1], "category": row[2],
                "description": row[3], "price": float(row[4]) if row[4] is not None else None,
                "currency": row[5], "image": row[6], "affiliateUrl": row[7],
                "featured": bool(row[8]),
            })
            if item and item["id"] not in known_ids:
                item["source"] = "conexia_imported"
                products.append(item)
                known_ids.add(item["id"])
    except Exception:
        pass

    return jsonify({"count": len(products), "products": products}), 200, {
        "Cache-Control": "public, max-age=60"
    }


def register_public_affiliate_catalog(app):
    app.register_blueprint(bp)
