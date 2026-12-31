import json
import os
import re
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import requests
from flask import Blueprint, jsonify, request, session
import mercadolibre_oauth as oauth
import catalog_import

bp = Blueprint("catalog_candidates", __name__)
AFFILIATE_HOSTS = {"meli.la", "mercadolibre.com.ar", "www.mercadolibre.com.ar", "articulo.mercadolibre.com.ar"}
PRODUCT_HOSTS = {"meli.la", "mercadolibre.com.ar", "www.mercadolibre.com.ar", "articulo.mercadolibre.com.ar"}
# Mercado Libre puede resolver los enlaces cortos de forma distinta para clientes automatizados.
# Usamos cabeceras de navegador y preferencia regional argentina para obtener la misma
# resolución de destino que ve una persona en el navegador, sin aceptar dominios externos.
PRODUCT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
    "Cache-Control": "no-cache",
}

class ProductMetadataParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.title_parts = []
        self.in_title = False
        self.canonical = ""
        self.in_jsonld = False
        self.jsonld_parts = []
        self.jsonld_documents = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag.lower() == "meta":
            key = (values.get("property") or values.get("name") or "").strip().lower()
            content = (values.get("content") or "").strip()
            if key and content:
                self.meta.setdefault(key, content)
        elif tag.lower() == "link" and "canonical" in (values.get("rel") or "").lower():
            self.canonical = values.get("href") or ""
        elif tag.lower() == "title":
            self.in_title = True
        elif tag.lower() == "script" and "ld+json" in (values.get("type") or "").lower():
            self.in_jsonld = True
            self.jsonld_parts = []

    def handle_endtag(self, tag):
        if tag.lower() == "title":
            self.in_title = False
        elif tag.lower() == "script" and self.in_jsonld:
            raw = "".join(self.jsonld_parts).strip()
            if raw:
                try:
                    self.jsonld_documents.append(json.loads(raw))
                except (ValueError, TypeError):
                    pass
            self.in_jsonld = False
            self.jsonld_parts = []

    def handle_data(self, data):
        if self.in_title and data.strip():
            self.title_parts.append(data.strip())
        if self.in_jsonld:
            self.jsonld_parts.append(data)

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
    price = parse_market_price(data.get("price"))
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

def parse_market_price(value):
    raw = re.sub(r"[^0-9.,-]", "", str(value or "").strip())
    if not raw or not re.search(r"\d", raw):
        return None
    if "," in raw and "." in raw:
        # El último separador suele indicar los decimales.
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        parts = raw.split(",")
        if len(parts) > 1 and all(len(part) == 3 for part in parts[1:]):
            raw = "".join(parts)
        else:
            raw = raw.replace(",", ".")
    elif "." in raw:
        parts = raw.split(".")
        if len(parts) > 1 and all(len(part) == 3 for part in parts[1:]) and len(parts[0]) <= 3:
            raw = "".join(parts)
    try:
        parsed = Decimal(raw)
        return parsed if parsed.is_finite() and parsed >= 0 else None
    except InvalidOperation:
        return None

def _validated_product_url(value):
    """Validate every URL before making an outbound product-page request."""
    candidate = valid_https(value)
    host = (urlparse(candidate).hostname or "").lower()
    if host not in PRODUCT_HOSTS:
        raise ValueError("El enlace debe permanecer dentro de los dominios de Mercado Libre.")
    return candidate


def _schema_text(value):
    """Return a short human-readable value from common Schema.org shapes."""
    if isinstance(value, dict):
        value = value.get("name") or value.get("value") or value.get("@id") or ""
    if isinstance(value, list):
        value = ", ".join(filter(None, (_schema_text(item) for item in value)))
    return re.sub(r"\s+", " ", str(value or "")).strip()[:160]


def _breadcrumb_names(value):
    names = []
    def walk(node):
        if isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            types = node.get("@type", [])
            if isinstance(types, str):
                types = [types]
            if any(str(item).lower() == "breadcrumblist" for item in types):
                elements = node.get("itemListElement", [])
                if isinstance(elements, list):
                    for element in elements:
                        if not isinstance(element, dict):
                            continue
                        item = element.get("item") or {}
                        name = _schema_text(item.get("name") if isinstance(item, dict) else item)
                        if not name:
                            name = _schema_text(element.get("name"))
                        if name and (not names or names[-1].casefold() != name.casefold()):
                            names.append(name)
            for key, child in node.items():
                if key not in {"@context", "itemListElement"}:
                    walk(child)
    walk(value)
    return names


def _product_id_from_urls(*values):
    for value in values:
        match = re.search(r"\bMLA(?:U)?-?\d{6,}\b", str(value or ""), re.I)
        if match:
            return match.group(0).replace("-", "").upper()
    return ""


def _api_attribute_values(attributes):
    values = {}
    for attribute in attributes if isinstance(attributes, list) else []:
        if not isinstance(attribute, dict):
            continue
        key = str(attribute.get("id") or "").upper()
        value = attribute.get("value_name")
        if not value:
            entries = attribute.get("values") or []
            if entries and isinstance(entries[0], dict):
                value = entries[0].get("name")
        if key and value:
            values[key] = _schema_text(value)
    return values


def _official_api_product_metadata(product_id, original_url):
    """Use Mercado Libre's authenticated public resources when page HTML is blocked."""
    access_token = oauth.get_access_token()
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
    }
    api_root = "https://api.mercadolibre.com"
    user_product = {}
    item_id = product_id

    if product_id.startswith("MLAU"):
        response = requests.get(
            f"{api_root}/user-products/{product_id}",
            headers=headers, timeout=15,
        )
        response.raise_for_status()
        user_product = response.json()
        seller_id = user_product.get("user_id")
        if not seller_id or not str(seller_id).isdigit():
            raise ValueError("La API no devolvió una publicación asociada al producto.")
        search_response = requests.get(
            f"{api_root}/users/{int(seller_id)}/items/search",
            params={"user_product_id": product_id, "limit": 50},
            headers=headers, timeout=15,
        )
        search_response.raise_for_status()
        item_ids = search_response.json().get("results") or []
        if not item_ids:
            raise ValueError("No encontramos una publicación asociada a ese producto.")
        item_id = str(item_ids[0])
        if not re.fullmatch(r"MLA\d{6,}", item_id):
            raise ValueError("Mercado Libre devolvió un identificador de publicación no válido.")

    item_response = requests.get(
        f"{api_root}/items/{item_id}", headers=headers, timeout=15,
    )
    item_response.raise_for_status()
    item = item_response.json()
    if not isinstance(item, dict) or not item.get("id"):
        raise ValueError("La API de Mercado Libre no devolvió una ficha válida.")

    attributes = _api_attribute_values(user_product.get("attributes"))
    attributes.update(_api_attribute_values(item.get("attributes")))
    category_id = str(item.get("category_id") or "")
    category = category_id or "Sin categoría"
    if category_id:
        try:
            category_response = requests.get(
                f"{api_root}/categories/{category_id}",
                headers=headers, timeout=10,
            )
            category_response.raise_for_status()
            category = str(category_response.json().get("name") or category_id)
        except (requests.RequestException, ValueError, TypeError):
            pass

    description = ""
    try:
        description_response = requests.get(
            f"{api_root}/items/{item_id}/description",
            headers=headers, timeout=10,
        )
        description_response.raise_for_status()
        description = str(description_response.json().get("plain_text") or "")
    except (requests.RequestException, ValueError, TypeError):
        pass

    pictures = item.get("pictures") or []
    image = ""
    if pictures and isinstance(pictures[0], dict):
        image = pictures[0].get("secure_url") or pictures[0].get("url") or ""
    if not image:
        image = item.get("thumbnail") or ""
    if image.startswith("http://"):
        image = "https://" + image[len("http://"):]
    if image:
        image = valid_https(image)

    name = str(item.get("title") or user_product.get("name") or "").strip()
    if not name:
        raise ValueError("Mercado Libre no devolvió el nombre del producto.")
    price_data = {}
    try:
        price_response = requests.get(
            f"{api_root}/items/{item_id}/sale_price",
            params={"context": "channel_marketplace"},
            headers=headers, timeout=10,
        )
        price_response.raise_for_status()
        price_data = price_response.json()
    except (requests.RequestException, ValueError, TypeError):
        pass
    price = parse_market_price(price_data.get("amount") or item.get("price"))
    product_attributes = [
        {"name": key.replace("_", " ").title(), "value": value}
        for key, value in attributes.items()
    ][:20]
    return {
        "id": product_id,
        "name": name[:180],
        "category": category[:80] or "Sin categoría",
        "category_path": category,
        "brand": attributes.get("BRAND", ""),
        "model": attributes.get("MODEL", ""),
        "sku": attributes.get("SELLER_SKU") or attributes.get("SKU", ""),
        "mpn": attributes.get("MPN", ""),
        "gtin": attributes.get("GTIN", ""),
        "attributes": product_attributes,
        "description": description[:2000],
        "price": price,
        "currency": str(price_data.get("currency_id") or item.get("currency_id") or "ARS").upper(),
        "image": image,
        "source_url": original_url,
    }


def _is_social_profile_url(value):
    """Identify Mercado Libre social/profile pages, not individual product listings."""
    path = (urlparse(str(value or "")).path or "").strip("/")
    parts = [part.casefold() for part in path.split("/") if part]
    return bool(parts and parts[0] == "social")


def extract_product_metadata(url):
    original = _validated_product_url(url)
    if _is_social_profile_url(original):
        raise ValueError("Este enlace abre un perfil social de Mercado Libre, no una publicación individual. Pegá el enlace de un producto.")
    current_url = original
    max_redirects = 5
    redirect_statuses = {301, 302, 303, 307, 308}
    try:
        for redirect_count in range(max_redirects + 1):
            # Never let the HTTP client follow a Location before we validate it.
            response = requests.get(
                current_url, headers=PRODUCT_HEADERS, timeout=15,
                allow_redirects=False,
            )
            status_code = getattr(response, "status_code", 200)
            if status_code in redirect_statuses:
                location = (getattr(response, "headers", {}) or {}).get("Location")
                response.close()
                if not location:
                    raise ValueError("Mercado Libre devolvió una redirección sin destino.")
                if redirect_count >= max_redirects:
                    raise ValueError("El enlace contiene demasiadas redirecciones.")
                next_url = _validated_product_url(urljoin(current_url, location))
                if _is_social_profile_url(next_url):
                    raise ValueError("Este enlace redirige a un perfil social de Mercado Libre, no a una publicación individual. Pegá el enlace del producto.")
                current_url = next_url
                continue
            response.raise_for_status()
            final_url = _validated_product_url(getattr(response, "url", "") or current_url)
            page_html = response.text[:2_000_000]
            response.close()
            break
        else:
            raise ValueError("El enlace contiene demasiadas redirecciones.")
    except ValueError:
        raise
    except requests.RequestException as exc:
        # Si Mercado Libre bloquea el HTML, intentar la API oficial cuando el
        # enlace redirigido permita identificar el ítem o User Product.
        response = getattr(exc, "response", None)
        status_code = getattr(response, "status_code", None)
        if status_code == 403:
            product_id = _product_id_from_urls(current_url, original)
            if product_id:
                try:
                    return _official_api_product_metadata(product_id, original)
                except Exception:
                    # No exponer tokens ni detalles internos de la integración.
                    pass
            message = (
                "Mercado Libre rechazó el acceso automático a esta publicación (HTTP 403). "
                "No pudimos recuperar la ficha por la vía oficial; revisá que la cuenta de "
                "Mercado Libre esté conectada en CONEXIA e intentá nuevamente."
            )
        elif status_code == 429:
            message = (
                "Mercado Libre limitó temporalmente las consultas (HTTP 429). "
                "Esperá un momento antes de volver a intentar."
            )
        elif status_code == 404:
            message = "Mercado Libre respondió que la publicación no está disponible (HTTP 404)."
        elif status_code:
            message = (
                f"Mercado Libre no permitió recuperar la publicación (HTTP {status_code}). "
                "Revisá que siga disponible e intentá más tarde."
            )
        else:
            message = (
                "No pudimos completar la conexión con Mercado Libre. "
                "Revisá tu conexión e intentá otra vez."
            )
        raise ValueError(message) from exc

    parser = ProductMetadataParser()
    parser.feed(page_html)
    meta = parser.meta
    canonical = parser.canonical or final_url
    if _is_social_profile_url(final_url) or _is_social_profile_url(canonical):
        raise ValueError("Mercado Libre devolvió un perfil social de CONEXIA, no la publicación individual del producto. Pegá el enlace directo del producto.")

    # Mercado Libre suele incluir el producto dentro de JSON-LD aunque omita
    # los metadatos Open Graph de precio y categoría.
    products = []
    def collect_products(value):
        if isinstance(value, list):
            for entry in value:
                collect_products(entry)
        elif isinstance(value, dict):
            types = value.get("@type", [])
            if isinstance(types, str):
                types = [types]
            if any(str(item).lower() == "product" for item in types):
                products.append(value)
            for key, entry in value.items():
                if key != "@context":
                    collect_products(entry)
    for document in parser.jsonld_documents:
        collect_products(document)
    structured = products[0] if products else {}

    product_id_match = re.search(r"\bMLA(?:U)?-?\d{6,}\b", final_url + " " + canonical + " " + page_html, re.I)
    if not product_id_match:
        raise ValueError("No pudimos identificar el código del producto en esa publicación.")
    product_id = product_id_match.group(0).replace("-", "").upper()

    name = structured.get("name") or meta.get("og:title") or meta.get("twitter:title") or " ".join(parser.title_parts)
    name = re.sub(r"\s*[|·-]\s*Mercado\s*Libre.*$", "", str(name), flags=re.I).strip()
    # Si el sitio agrega el precio al título, no lo guardamos como parte del nombre.
    name = re.sub(r"\s+(?:-|·)\s*\$\s*[\d.,]+\s*$", "", name).strip()
    if not name:
        raise ValueError("Mercado Libre no entregó el nombre del producto en esa página.")
    name = name[:180]

    structured_image = structured.get("image") or ""
    if isinstance(structured_image, list):
        structured_image = next((item.get("url") if isinstance(item, dict) else item for item in structured_image if item), "")
    elif isinstance(structured_image, dict):
        structured_image = structured_image.get("url") or structured_image.get("contentUrl") or ""
    image = meta.get("og:image") or meta.get("twitter:image") or structured_image or ""
    if image.startswith("//"):
        image = "https:" + image
    elif image.startswith("http://"):
        image = "https://" + image[len("http://"):]
    if image:
        image = valid_https(image)

    description = meta.get("og:description") or meta.get("description") or _schema_text(structured.get("description"))
    structured_category = _schema_text(structured.get("category"))
    breadcrumb_names = []
    for document in parser.jsonld_documents:
        breadcrumb_names.extend(_breadcrumb_names(document))
    category_path_parts = []
    for label in breadcrumb_names:
        if not category_path_parts or category_path_parts[-1].casefold() != label.casefold():
            category_path_parts.append(label)
    category_path = " > ".join(category_path_parts)[:240]
    category = (meta.get("product:category") or meta.get("og:category") or meta.get("category")
                or structured_category or (category_path_parts[-1] if category_path_parts else "")).strip()
    category = category[:80] or "Sin categoría"
    brand = _schema_text(structured.get("brand"))
    model = _schema_text(structured.get("model"))
    sku = _schema_text(structured.get("sku"))
    mpn = _schema_text(structured.get("mpn"))
    gtin = _schema_text(structured.get("gtin") or structured.get("gtin13") or structured.get("gtin12"))
    raw_properties = structured.get("additionalProperty") or []
    if isinstance(raw_properties, dict):
        raw_properties = [raw_properties]
    attributes = []
    if isinstance(raw_properties, list):
        for prop in raw_properties[:20]:
            if not isinstance(prop, dict):
                continue
            label = _schema_text(prop.get("name"))
            value = _schema_text(prop.get("value") or prop.get("valueReference"))
            if label and value:
                attributes.append({"name": label[:80], "value": value[:120]})
    offers = structured.get("offers") or {}
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    if not isinstance(offers, dict):
        offers = {}
    raw_price = meta.get("product:price:amount") or meta.get("og:price:amount") or meta.get("price") or offers.get("price") or offers.get("lowPrice") or ""
    price = parse_market_price(raw_price)
    # Algunas publicaciones omiten el precio estructurado, pero lo incluyen
    # al final de la descripción Open Graph: "$ 260.999 en Mercado Libre".
    # Sólo usamos ese formato explícito como respaldo; no inferimos precios
    # de texto libre, cuotas ni importes sin contexto.
    description_price_match = None
    if price is None and description:
        description_price_match = re.search(
            r"\$\s*([0-9][0-9.,]*)\s*(?:ARS\s*)?en\s+Mercado\s+Libre\b",
            description,
            flags=re.I,
        )
        if description_price_match:
            price = parse_market_price(description_price_match.group(1))
    currency = (meta.get("product:price:currency") or meta.get("og:price:currency") or offers.get("priceCurrency") or "ARS").upper()
    if not re.fullmatch(r"[A-Z]{3}", currency):
        currency = "ARS"
    return {
        "id": product_id, "name": name, "category": category,
        "category_path": category_path, "brand": brand, "model": model,
        "sku": sku, "mpn": mpn, "gtin": gtin, "attributes": attributes,
        "description": description[:2000], "price": price,
        "currency": currency, "image": image, "source_url": original,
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

@bp.post("/api/admin/candidates/preview-link")
def preview_candidate_link():
    """Recover product metadata without writing to the database."""
    if not authorized():
        return jsonify({"error":"Necesitás iniciar sesión como administrador."}), 401
    payload = request.get_json(silent=True) or {}
    try:
        source_url = valid_https(payload.get("url"))
        if not source_url:
            raise ValueError("Pegá el enlace del producto.")
        product = extract_product_metadata(source_url)
        return jsonify({"success":True,"preview":product}), 200, {"Cache-Control":"no-store"}
    except ValueError as exc:
        return jsonify({"error":str(exc)}), 400
    except Exception:
        return jsonify({"error":"No se pudo recuperar la ficha. Intentá nuevamente."}), 503


@bp.post("/api/admin/candidates/import-link")
def import_candidate_link():
    if not authorized():
        return jsonify({"error":"Necesitás iniciar sesión como administrador."}), 401
    payload = request.get_json(silent=True) or {}
    try:
        source_url = valid_https(payload.get("url"))
        if not source_url:
            raise ValueError("Pegá el enlace del producto.")
        product = extract_product_metadata(source_url)
        with oauth._db() as conn:
            ensure_tables(conn)
            cursor = conn.execute("""INSERT INTO catalog_candidates
                (id,name,category,description,price,currency,image_url,source_url,status,updated_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'pending',NOW())
                ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name,category=EXCLUDED.category,
                description=EXCLUDED.description,price=EXCLUDED.price,currency=EXCLUDED.currency,
                image_url=EXCLUDED.image_url,source_url=EXCLUDED.source_url,updated_at=NOW()
                WHERE catalog_candidates.status <> 'published'
                RETURNING id""",
                (product["id"],product["name"],product["category"],product["description"],product["price"],
                 product["currency"],product["image"],product["source_url"]))
            if cursor.fetchone() is None:
                raise ValueError("Este producto ya está publicado; no modificamos la ficha existente.")
        return jsonify({"success":True,"message":"Producto detectado y guardado como candidato. Revisá los datos antes de publicarlo.","candidate":product}), 200
    except ValueError as exc:
        return jsonify({"error":str(exc)}), 400
    except Exception:
        return jsonify({"error":"No se pudo guardar el candidato. Intentá nuevamente."}), 503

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

@bp.patch("/api/admin/candidates/<candidate_id>")
def update_candidate(candidate_id):
    if not authorized():
        return jsonify({"error":"Necesitás iniciar sesión como administrador."}), 401
    payload = request.get_json(silent=True) or {}
    category = str(payload.get("category") or "").strip()
    if not category or len(category) > 80:
        return jsonify({"error":"Completá una categoría de hasta 80 caracteres."}), 400
    try:
        price = parse_market_price(payload.get("price"))
        if price is not None and (not price.is_finite() or price < 0 or price > Decimal("999999999999.99")):
            raise ValueError("El precio no es válido.")
        with oauth._db() as conn:
            ensure_tables(conn)
            cursor = conn.execute("""UPDATE catalog_candidates
                SET category=%s,price=%s,updated_at=NOW()
                WHERE id=%s AND status <> 'published'
                RETURNING id""", (category, price, candidate_id))
            if cursor.fetchone() is None:
                return jsonify({"error":"No encontramos el candidato pendiente."}), 404
        return jsonify({"success":True,"message":"Ficha actualizada. Sigue pendiente del enlace afiliado."}), 200
    except ValueError as exc:
        return jsonify({"error":str(exc)}), 400
    except Exception:
        return jsonify({"error":"No se pudo actualizar la ficha."}), 503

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
