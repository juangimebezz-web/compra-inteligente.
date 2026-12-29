"""Puente privado de administración de catálogo para LLOS.

Sólo acepta llamadas servidor-a-servidor autenticadas con CONEXIA_LLOS_TOKEN.
No comparte cookies administrativas ni expone credenciales de CONEXIA al navegador.
"""
import hmac
import os

from flask import Blueprint, jsonify, request

import catalog_candidates as candidates
import catalog_import
import mercadolibre_oauth as oauth

llos_admin_bp = Blueprint("llos_admin_bridge", __name__)
MAX_BODY = 12000


def _authorized():
    expected = os.getenv("CONEXIA_LLOS_TOKEN", "").strip()
    received = request.headers.get("Authorization", "")
    if not expected or not received.startswith("Bearer "):
        return False
    return hmac.compare_digest(received[7:].strip(), expected)


def _error(message, status):
    return jsonify({"error": message}), status, {"Cache-Control": "no-store"}


@llos_admin_bp.post("/api/llos/admin/action")
def llos_admin_action():
    request.max_content_length = MAX_BODY
    if request.content_length is not None and request.content_length > MAX_BODY:
        return _error("La solicitud supera el tamaño permitido.", 413)
    if not os.getenv("CONEXIA_LLOS_TOKEN", "").strip():
        return _error("La conexión privada con LLOS todavía no está configurada.", 503)
    if not _authorized():
        return _error("No autorizado.", 401)

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _error("Solicitud no válida.", 400)
    action = payload.get("action")

    if action == "preview":
        url = payload.get("url")
        if not isinstance(url, str) or len(url) > 2048:
            return _error("Pegá un enlace válido de Mercado Libre.", 400)
        try:
            product = candidates.extract_product_metadata(url)
            return jsonify({"success": True, "preview": product}), 200, {"Cache-Control": "no-store"}
        except ValueError as exc:
            return _error(str(exc), 400)
        except Exception:
            return _error("No se pudo recuperar la ficha. Intentá nuevamente.", 503)

    if action == "list":
        try:
            with oauth._db() as conn:
                candidates.ensure_tables(conn)
                rows = conn.execute("""SELECT id,name,category,description,price,currency,image_url,source_url,affiliate_url,status
                    FROM catalog_candidates ORDER BY updated_at DESC LIMIT 1000""").fetchall()
            items = [
                {"id": r[0], "name": r[1], "category": r[2], "description": r[3],
                 "price": float(r[4]) if r[4] is not None else None, "currency": r[5],
                 "image": r[6], "source_url": r[7], "affiliate_url": r[8], "status": r[9]}
                for r in rows
            ]
            return jsonify({"success": True, "count": len(items), "candidates": items}), 200, {"Cache-Control": "no-store"}
        except Exception:
            return _error("No se pudieron consultar los candidatos.", 503)

    if action == "save":
        product = payload.get("candidate")
        if not isinstance(product, dict):
            return _error("No hay una ficha previa para guardar.", 400)
        try:
            clean = candidates.clean_product(product)
            with oauth._db() as conn:
                candidates.ensure_tables(conn)
                cursor = conn.execute("""INSERT INTO catalog_candidates
                    (id,name,category,description,price,currency,image_url,source_url,status,updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'pending',NOW())
                    ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name,category=EXCLUDED.category,
                    description=EXCLUDED.description,price=EXCLUDED.price,currency=EXCLUDED.currency,
                    image_url=EXCLUDED.image_url,source_url=EXCLUDED.source_url,updated_at=NOW()
                    WHERE catalog_candidates.status <> 'published'
                    RETURNING id""",
                    (clean["id"], clean["name"], clean["category"], clean["description"],
                     clean["price"], clean["currency"], clean["image"], clean["source"]))
                if cursor.fetchone() is None:
                    raise ValueError("Este producto ya está publicado; no modificamos la ficha existente.")
            return jsonify({"success": True, "message": "Candidato guardado. Todavía no está publicado.", "id": clean["id"]}), 200, {"Cache-Control": "no-store"}
        except (ValueError, ArithmeticError) as exc:
            return _error(str(exc), 400)
        except Exception:
            return _error("No se pudo guardar el candidato.", 503)

    if action == "update":
        candidate_id = str(payload.get("id") or "").strip()
        category = str(payload.get("category") or "").strip()
        if not candidate_id or len(candidate_id) > 80 or not category or len(category) > 80:
            return _error("Indicá el identificador y una categoría válida.", 400)
        try:
            price = candidates.parse_market_price(payload.get("price"))
            if price is not None and (not price.is_finite() or price < 0 or price > candidates.Decimal("999999999999.99")):
                raise ValueError("El precio no es válido.")
            with oauth._db() as conn:
                candidates.ensure_tables(conn)
                cursor = conn.execute("""UPDATE catalog_candidates SET category=%s,price=%s,updated_at=NOW()
                    WHERE id=%s AND status <> 'published' RETURNING id""", (category, price, candidate_id))
                if cursor.fetchone() is None:
                    return _error("No encontramos el candidato pendiente.", 404)
            return jsonify({"success": True, "message": "Ficha actualizada; sigue pendiente del enlace afiliado."}), 200, {"Cache-Control": "no-store"}
        except ValueError as exc:
            return _error(str(exc), 400)
        except Exception:
            return _error("No se pudo actualizar la ficha.", 503)

    if action == "publish":
        candidate_id = str(payload.get("id") or "").strip()
        if not candidate_id or len(candidate_id) > 80:
            return _error("Identificador de producto no válido.", 400)
        try:
            affiliate_url = candidates.valid_https(payload.get("affiliate_url"), affiliate=True)
            if not affiliate_url:
                raise ValueError("Falta el enlace afiliado.")
            with oauth._db() as conn:
                candidates.ensure_tables(conn)
                catalog_import._ensure_catalog_table(conn)
                row = conn.execute("""SELECT id,name,category,description,price,currency,image_url
                    FROM catalog_candidates WHERE id=%s AND status <> 'published'""", (candidate_id,)).fetchone()
                if not row:
                    return _error("No encontramos el candidato pendiente.", 404)
                inserted = conn.execute("""INSERT INTO catalog_products
                    (id,name,category,description,price,currency,image_url,affiliate_url,featured,updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,FALSE,NOW())
                    ON CONFLICT (id) DO NOTHING""", (*row, affiliate_url))
                if inserted.rowcount != 1:
                    raise ValueError("Ya existe un producto publicado con ese identificador. No se modificó.")
                conn.execute("UPDATE catalog_candidates SET affiliate_url=%s,status='published',updated_at=NOW() WHERE id=%s",
                             (affiliate_url, candidate_id))
            return jsonify({"success": True, "message": "Producto publicado en el catálogo."}), 200, {"Cache-Control": "no-store"}
        except ValueError as exc:
            return _error(str(exc), 400)
        except Exception:
            return _error("No se pudo publicar el producto.", 503)

    return _error("Acción no permitida.", 400)


def register_llos_admin_bridge(app):
    app.register_blueprint(llos_admin_bp)
