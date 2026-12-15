import os
import re
from decimal import Decimal
from urllib.parse import urlparse

from flask import Blueprint, jsonify, request, session
import mercadolibre_oauth as oauth
import catalog_import

bp = Blueprint("catalog_candidates", __name__)
AFFILIATE_HOSTS = {"meli.la", "mercadolibre.com.ar", "www.mercadolibre.com.ar", "articulo.mercadolibre.com.ar"}

def ensure_tables(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS catalog_candidates (
            id VARCHAR(80) PRIMARY KEY,
            name VARCHAR(180) NOT NULL,
            category VARCHAR(80) NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            price NUMERIC(14,2),
            currency VARCHAR(3) NOT NULL DEFAULT 'ARS',
            image_url TEXT NOT NULL DEFAULT '',
            source_url TEXT NOT NULL DEFAULT '',
            affiliate_url TEXT NOT NULL DEFAULT '',
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """)

def authorized():
    if session.get("admin_authenticated") is True:
        # Listing candidates is read-only; browsers may omit Origin on GET.
        # Keep strict Origin validation for every state-changing request.
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            return True
        return catalog_import._admin_origin_allowed()
    return oauth._admin_authorized() is True

def valid_https(value, affiliate=False):
    value = str(value or "").strip()
    if not value:
        return ""
    p = urlparse(value)
    host = (p.hostname or "").lower()
    if p.scheme != "https" or not host or p.username or p.password or p.port not in (None, 443):
        raise ValueError("Las direcciones deben ser enlaces HTTPS válidos.")
    if affiliate and host not in AFFILIATE_HOSTS:
        raise ValueError("El enlace afiliado debe pertenecer a Mercado Libre o meli.la.")
    return value

def clean_product(data):
    pid = str(data.get("id") or "").strip()
    name = str(data.get("name") or "").strip()
    category = str(data.get("category") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", pid):
        raise ValueError("El identificador del producto no es válido.")
    if not name or len(name) > 180 or not category or len(category) > 80:
        raise ValueError("Completá el nombre y la categoría (máximo 180 y 80 caracteres).")
    raw_price = str(data.get("price") or "").strip().replace(",", ".")
    price = Decimal(raw_price) if raw_price else None
    if price is not None and (not price.is_finite() or price < 0 or price > Decimal("999999999999.99")):
        raise ValueError("El precio no es válido.")
    currency = str(data.get("currency") or "ARS").upper()
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("La moneda debe ser un código de tres letras.")
    return {
        "id": pid, "name": name, "category": category,
        "description": str(data.get("description") or "")[:2000],
        "price": price, "currency": currency,
        "image": valid_https(data.get("image")),
        "source": valid_https(data.get("source_url")),
    }

@bp.get("/api/admin/candidates")
def list_candidates():
    if not authorized():
        return jsonify({"error": "Necesitás iniciar sesión como administrador."}), 401
    try:
        with oauth._db() as conn:
            ensure_tables(conn)
            rows = conn.execute("""SELECT id,name,category,description,price,currency,image_url,source_url,affiliate_url,status
                FROM catalog_candidates ORDER BY updated_at DESC LIMIT 1000""").fetchall()
        return jsonify({"count": len(rows), "candidates": [
            {"id":r[0],"name":r[1],"category":r[2],"description":r[3],"price":float(r[4]) if r[4] is not None else None,
             "currency":r[5],"image":r[6],"source_url":r[7],"affiliate_url":r[8],"status":r[9]} for r in rows
        ]}), 200, {"Cache-Control":"no-store"}
    except Exception:
        return jsonify({"error":"No se pudieron consultar los candidatos."}), 503

@bp.post("/api/admin/candidates")
def save_candidates():
    if not authorized():
        return jsonify({"error":"Necesitás iniciar sesión como administrador."}), 401
    payload = request.get_json(silent=True) or {}
    items = payload.get("candidates", [])
    if not isinstance(items, list) or not items or len(items) > 1000:
        return jsonify({"error":"Enviá entre 1 y 1.000 candidatos por lote."}), 400
    try:
        cleaned = [clean_product(item) for item in items]
        if len({p["id"] for p in cleaned}) != len(cleaned):
            raise ValueError("Hay identificadores repetidos en el lote.")
        with oauth._db() as conn:
            ensure_tables(conn)
            for p in cleaned:
                conn.execute("""INSERT INTO catalog_candidates
                    (id,name,category,description,price,currency,image_url,source_url,status,updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'pending',NOW())
                    ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name,category=EXCLUDED.category,
                    description=EXCLUDED.description,price=EXCLUDED.price,currency=EXCLUDED.currency,
                    image_url=EXCLUDED.image_url,source_url=EXCLUDED.source_url,updated_at=NOW()
                    WHERE catalog_candidates.status <> 'published'""",
                    (p["id"],p["name"],p["category"],p["description"],p["price"],p["currency"],p["image"],p["source"]))
        return jsonify({"success":True,"saved":len(cleaned),"message":"Candidatos guardados; todavía no están publicados."}), 200
    except (ValueError, ArithmeticError) as exc:
        return jsonify({"error":str(exc)}), 400
    except Exception:
        return jsonify({"error":"No se pudieron guardar los candidatos."}), 503

@bp.post("/api/admin/candidates/<candidate_id>/publish")
def publish_candidate(candidate_id):
    if not authorized():
        return jsonify({"error":"Necesitás iniciar sesión como administrador."}), 401
    payload = request.get_json(silent=True) or {}
    try:
        affiliate_url = valid_https(payload.get("affiliate_url"), affiliate=True)
        if not affiliate_url:
            raise ValueError("Falta el enlace afiliado.")
        with oauth._db() as conn:
            ensure_tables(conn)
            catalog_import._ensure_catalog_table(conn)
            row = conn.execute("""SELECT id,name,category,description,price,currency,image_url
                FROM catalog_candidates WHERE id=%s AND status <> 'published'""",(candidate_id,)).fetchone()
            if not row:
                return jsonify({"error":"No encontramos el candidato pendiente."}), 404
            inserted = conn.execute("""INSERT INTO catalog_products
                (id,name,category,description,price,currency,image_url,affiliate_url,featured,updated_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,FALSE,NOW())
                ON CONFLICT (id) DO NOTHING""", (*row,affiliate_url))
            if inserted.rowcount != 1:
                raise ValueError("Ya existe un producto publicado con ese identificador. No se modificó.")
            conn.execute("UPDATE catalog_candidates SET affiliate_url=%s,status='published',updated_at=NOW() WHERE id=%s",(affiliate_url,candidate_id))
        return jsonify({"success":True,"message":"Producto enviado al catálogo publicado."}), 200
    except ValueError as exc:
        return jsonify({"error":str(exc)}), 400
    except Exception:
        return jsonify({"error":"No se pudo publicar el producto."}), 503

@bp.delete("/api/admin/candidates/<candidate_id>")
def delete_candidate(candidate_id):
    if not authorized():
        return jsonify({"error":"Necesitás iniciar sesión como administrador."}), 401
    try:
        with oauth._db() as conn:
            ensure_tables(conn)
            conn.execute("DELETE FROM catalog_candidates WHERE id=%s AND status <> 'published'",(candidate_id,))
        return jsonify({"success":True}), 200
    except Exception:
        return jsonify({"error":"No se pudo eliminar el candidato."}), 503

def register_candidate_routes(app):
    app.register_blueprint(bp)
