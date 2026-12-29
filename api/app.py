import os
import time
from threading import Lock

import requests
from flask import Flask, jsonify, request
from flask_cors import CORS

from mercadolibre_oauth import get_access_token, register_oauth_routes
from catalog_import import register_catalog_import_routes
from catalog_candidates import register_candidate_routes
from visitor_tracking import register_visitor_tracking_routes
from llos_chat_proxy import register_llos_chat_proxy
from llos_admin_bridge import register_llos_admin_bridge
from public_affiliate_catalog import register_public_affiliate_catalog

app = Flask(__name__)
_raw_origins = os.getenv(
    "CORS_ORIGINS",
    os.getenv(
        "CORS_ORIGIN",
        "https://compra-inteligente-zy8p.onrender.com,https://conexia-preview.onrender.com",
    ),
)
_allowed_origins = [origin.strip().rstrip("/") for origin in _raw_origins.split(",") if origin.strip()]
CORS(app, resources={
    r"/api/admin/.*": {"origins": _allowed_origins, "supports_credentials": True},
    r"/api/.*": {"origins": _allowed_origins, "supports_credentials": False},
})
register_oauth_routes(app)
register_catalog_import_routes(app)
register_candidate_routes(app)
register_visitor_tracking_routes(app)
register_llos_chat_proxy(app)
register_llos_admin_bridge(app)
register_public_affiliate_catalog(app)

ML_SEARCH_URL = "https://api.mercadolibre.com/sites/MLA/search"
CACHE_SECONDS = 60
_cache = {}
_cache_lock = Lock()


@app.get("/health")
def health():
    return jsonify({"status": "ok", "service": "compra-inteligente-catalog-api"})


@app.get("/api/catalog/search")
def search_catalog():
    query = (request.args.get("q") or "").strip()
    if len(query) < 2:
        return jsonify({"error": "Ingresá al menos 2 caracteres para buscar."}), 400

    try:
        limit = min(max(int(request.args.get("limit", 30)), 1), 50)
        offset = min(max(int(request.args.get("offset", 0)), 0), 1000)
    except ValueError:
        return jsonify({"error": "Los parámetros limit y offset deben ser números."}), 400

    category = (request.args.get("category") or "").strip()
    cache_key = (query.casefold(), limit, offset, category)
    now = time.time()

    try:
        access_token = get_access_token()
    except RuntimeError:
        return jsonify({
            "error": "La conexión con Mercado Libre todavía no está disponible. Revisá la autorización e intentá nuevamente."
        }), 503

    with _cache_lock:
        cached = _cache.get(cache_key)
        if cached and now - cached["time"] < CACHE_SECONDS:
            return jsonify(cached["data"])

    params = {"q": query, "limit": limit, "offset": offset}
    if category:
        params["category"] = category

    try:
        response = requests.get(
            ML_SEARCH_URL,
            params=params,
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
            timeout=12,
        )
        if response.status_code == 401:
            try:
                access_token = get_access_token(force_refresh=True, rejected_access_token=access_token)
            except RuntimeError:
                return jsonify({
                    "error": "La sesión de Mercado Libre venció o fue revocada. Volvé a conectar la cuenta e intentá nuevamente."
                }), 503
            response = requests.get(
                ML_SEARCH_URL,
                params=params,
                headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
                timeout=12,
            )
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException:
        return jsonify({"error": "No pudimos consultar Mercado Libre en este momento. Intentá nuevamente."}), 502
    except ValueError:
        return jsonify({"error": "Mercado Libre devolvió una respuesta no válida."}), 502

    results = []
    for item in payload.get("results", []):
        pictures = item.get("thumbnail") or ""
        if pictures.startswith("http://"):
            pictures = "https://" + pictures[len("http://"):]
        results.append({
            "id": item.get("id"),
            "title": item.get("title"),
            "price": item.get("price"),
            "currency_id": item.get("currency_id"),
            "condition": item.get("condition"),
            "permalink": item.get("permalink"),
            "thumbnail": pictures,
            "available_quantity": item.get("available_quantity"),
            "category_id": item.get("category_id"),
            "catalog_product_id": item.get("catalog_product_id"),
            "affiliate": False,
            "affiliate_url": None
        })

    paging = payload.get("paging", {})
    data = {
        "site_id": "MLA",
        "query": query,
        "paging": {
            "total": paging.get("total", 0),
            "offset": paging.get("offset", offset),
            "limit": paging.get("limit", limit)
        },
        "results": results,
        "notice": "Los resultados son publicaciones de Mercado Libre. No son enlaces de afiliado; solo se atribuirá comisión con enlaces afiliados verificados."
    }

    with _cache_lock:
        _cache[cache_key] = {"time": now, "data": data}
    return jsonify(data)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "10000")))
