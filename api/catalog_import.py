import csv
import io
import re
import secrets
import os
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

from flask import Blueprint, jsonify, request, session

import mercadolibre_oauth as oauth

catalog_import_bp = Blueprint("catalog_import", __name__)

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_ROWS = 1000
REQUIRED_COLUMNS = {"id", "name", "category", "affiliate_url"}
AFFILIATE_HOSTS = {
    "meli.la",
    "mercadolibre.com.ar",
    "www.mercadolibre.com.ar",
    "articulo.mercadolibre.com.ar",
}


def _ensure_catalog_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS catalog_products (
            id VARCHAR(80) PRIMARY KEY,
            name VARCHAR(180) NOT NULL,
            category VARCHAR(80) NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            price NUMERIC(14, 2),
            currency VARCHAR(3) NOT NULL DEFAULT 'ARS',
            image_url TEXT NOT NULL DEFAULT '',
            affiliate_url TEXT NOT NULL,
            featured BOOLEAN NOT NULL DEFAULT FALSE,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """)


def _https_url(value, field, allowed_hosts=None, required=False):
    value = (value or "").strip()
    if not value:
        if required:
            raise ValueError(field + " es obligatorio.")
        return ""
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host or parsed.username or parsed.password:
        raise ValueError(field + " debe ser una URL HTTPS válida.")
    if allowed_hosts is not None and host not in allowed_hosts:
        raise ValueError(field + " debe apuntar a Mercado Libre o meli.la.")
    if parsed.port not in (None, 443):
        raise ValueError(field + " no puede incluir un puerto personalizado.")
    return value


def _parse_product(row, line_number):
    product_id = (row.get("id") or "").strip()
    name = (row.get("name") or "").strip()
    category = (row.get("category") or "").strip()
    description = (row.get("description") or "").strip()

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", product_id):
        raise ValueError("Fila " + str(line_number) + ": id inválido (usá letras, números, punto, guion o guion bajo).")
    if not name or len(name) > 180:
        raise ValueError("Fila " + str(line_number) + ": name es obligatorio y admite hasta 180 caracteres.")
    if not category or len(category) > 80:
        raise ValueError("Fila " + str(line_number) + ": category es obligatoria y admite hasta 80 caracteres.")
    if len(description) > 2000:
        raise ValueError("Fila " + str(line_number) + ": description admite hasta 2000 caracteres.")

    raw_price = (row.get("price") or "").strip()
    if raw_price:
        try:
            price = Decimal(raw_price.replace(",", "."))
        except InvalidOperation as exc:
            raise ValueError("Fila " + str(line_number) + ": price debe ser un número.") from exc
        if not price.is_finite() or price < 0 or price > Decimal("999999999999.99"):
            raise ValueError("Fila " + str(line_number) + ": price está fuera del rango permitido.")
    else:
        price = None

    currency = (row.get("currency") or "ARS").strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("Fila " + str(line_number) + ": currency debe ser un código de 3 letras, por ejemplo ARS.")

    raw_featured = (row.get("featured") or "false").strip().lower()
    boolean_values = {
        "true": True, "1": True, "si": True, "sí": True, "yes": True,
        "false": False, "0": False, "no": False, "": False,
    }
    if raw_featured not in boolean_values:
        raise ValueError("Fila " + str(line_number) + ": featured debe ser true o false.")

    return {
        "id": product_id,
        "name": name,
        "category": category,
        "description": description,
        "price": price,
        "currency": currency,
        "image_url": _https_url(row.get("image"), "image"),
        "affiliate_url": _https_url(
            row.get("affiliate_url"), "affiliate_url",
            allowed_hosts=AFFILIATE_HOSTS, required=True
        ),
        "featured": boolean_values[raw_featured],
    }


def _admin_origin_allowed():
    raw_origins = os.getenv(
        "CORS_ORIGINS",
        os.getenv("CORS_ORIGIN", "https://compra-inteligente-zy8p.onrender.com"),
    )
    actual = urlparse(request.headers.get("Origin", "").strip())

    def normalized_origin(parsed):
        try:
            if (
                parsed.scheme.lower() != "https"
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or parsed.path not in ("", "/")
                or parsed.query
                or parsed.fragment
            ):
                return None
            return parsed.hostname.lower(), parsed.port or 443
        except ValueError:
            return None

    actual_origin = normalized_origin(actual)
    if actual_origin is None:
        return False
    allowed_origins = {
        normalized_origin(urlparse(origin.strip()))
        for origin in raw_origins.split(",")
        if origin.strip()
    }
    return actual_origin in allowed_origins


@catalog_import_bp.post("/api/admin/session/login")
def admin_session_login():
    if not _admin_origin_allowed():
        return jsonify({"error": "Origen no autorizado."}), 403, {"Cache-Control": "no-store"}
    payload = request.get_json(silent=True) or {}
    username = str(payload.get("username") or "")
    password = str(payload.get("password") or "")
    expected_user = os.getenv("OAUTH_ADMIN_USERNAME", "")
    expected_password = os.getenv("OAUTH_ADMIN_PASSWORD", "")
    if not expected_user or not expected_password:
        return jsonify({"error": "La protección administrativa no está configurada."}), 503
    if not (
        secrets.compare_digest(username, expected_user)
        and secrets.compare_digest(password, expected_password)
    ):
        return jsonify({"error": "Usuario o contraseña incorrectos."}), 401, {"Cache-Control": "no-store"}
    session.clear()
    session["admin_authenticated"] = True
    session.permanent = True
    return jsonify({"authenticated": True, "expires_in_days": 30}), 200, {
        "Cache-Control": "no-store"
    }


@catalog_import_bp.get("/api/admin/session")
def admin_session_status():
    return jsonify({"authenticated": session.get("admin_authenticated") is True}), 200, {
        "Cache-Control": "no-store"
    }


@catalog_import_bp.post("/api/admin/session/logout")
def admin_session_logout():
    if not _admin_origin_allowed():
        return jsonify({"error": "Origen no autorizado."}), 403, {"Cache-Control": "no-store"}
    session.clear()
    return jsonify({"authenticated": False}), 200, {"Cache-Control": "no-store"}


@catalog_import_bp.get("/api/catalog/products")
def list_imported_products():
    try:
        with oauth._db() as conn:
            _ensure_catalog_table(conn)
            rows = conn.execute("""
                SELECT id, name, category, description, price, currency,
                       image_url, affiliate_url, featured
                FROM catalog_products
                ORDER BY featured DESC, updated_at DESC, name ASC
            """).fetchall()
    except Exception:
        return jsonify({"error": "No se pudo consultar el catálogo adicional en este momento."}), 503

    products = []
    for row in rows:
        products.append({
            "id": row[0],
            "name": row[1],
            "category": row[2],
            "description": row[3],
            "price": float(row[4]) if row[4] is not None else None,
            "currency": row[5],
            "image": row[6],
            "affiliateUrl": row[7],
            "featured": bool(row[8]),
        })
    return jsonify({"count": len(products), "products": products}), 200, {
        "Cache-Control": "no-store"
    }


@catalog_import_bp.post("/api/admin/catalog/import")
def import_catalog_csv():
    if session.get("admin_authenticated") is True:
        if not _admin_origin_allowed():
            return jsonify({"error": "Origen no autorizado."}), 403, {"Cache-Control": "no-store"}
    else:
        admin_error = oauth._admin_response()
        if admin_error:
            return admin_error

    upload = request.files.get("file")
    if upload is None:
        return jsonify({"error": "Seleccioná un archivo CSV."}), 400

    raw = upload.read(MAX_UPLOAD_BYTES + 1)
    if not raw:
        return jsonify({"error": "El archivo CSV está vacío."}), 400
    if len(raw) > MAX_UPLOAD_BYTES:
        return jsonify({"error": "El archivo supera el máximo permitido de 5 MB."}), 413

    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return jsonify({"error": "El CSV debe estar codificado en UTF-8."}), 400

    reader = csv.DictReader(io.StringIO(content))
    if not reader.fieldnames:
        return jsonify({"error": "El CSV no contiene encabezados."}), 400

    headers = {str(header or "").strip().lower() for header in reader.fieldnames}
    missing = sorted(REQUIRED_COLUMNS - headers)
    if missing:
        return jsonify({
            "error": "Faltan columnas obligatorias: " + ", ".join(missing) + "."
        }), 400

    products = []
    seen_ids = set()
    try:
        for line_number, raw_row in enumerate(reader, start=2):
            if raw_row is None or all(not str(value or "").strip() for value in raw_row.values() if value is not None):
                continue
            if None in raw_row:
                raise ValueError("Fila " + str(line_number) + ": hay más valores que columnas.")
            normalized = {
                str(key or "").strip().lower(): str(value or "").strip()
                for key, value in raw_row.items()
            }
            product = _parse_product(normalized, line_number)
            if product["id"] in seen_ids:
                raise ValueError("Fila " + str(line_number) + ": el id está duplicado dentro del mismo archivo.")
            seen_ids.add(product["id"])
            products.append(product)
            if len(products) > MAX_ROWS:
                raise ValueError("El archivo supera el máximo de 1000 productos por importación.")
    except (ValueError, csv.Error) as exc:
        return jsonify({"error": str(exc)}), 400

    if not products:
        return jsonify({"error": "El CSV no contiene filas de productos."}), 400

    try:
        with oauth._db() as conn:
            _ensure_catalog_table(conn)
            for product in products:
                conn.execute("""
                    INSERT INTO catalog_products
                        (id, name, category, description, price, currency,
                         image_url, affiliate_url, featured, updated_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                    ON CONFLICT (id) DO UPDATE SET
                        name = EXCLUDED.name,
                        category = EXCLUDED.category,
                        description = EXCLUDED.description,
                        price = EXCLUDED.price,
                        currency = EXCLUDED.currency,
                        image_url = EXCLUDED.image_url,
                        affiliate_url = EXCLUDED.affiliate_url,
                        featured = EXCLUDED.featured,
                        updated_at = NOW()
                """, (
                    product["id"], product["name"], product["category"],
                    product["description"], product["price"], product["currency"],
                    product["image_url"], product["affiliate_url"], product["featured"],
                ))
    except Exception:
        return jsonify({"error": "No se pudo guardar el catálogo. No se modificaron los ocho productos afiliados originales."}), 503

    return jsonify({
        "success": True,
        "imported": len(products),
        "message": "Productos importados o actualizados correctamente.",
    }), 200, {"Cache-Control": "no-store"}


def register_catalog_import_routes(app):
    app.register_blueprint(catalog_import_bp)
