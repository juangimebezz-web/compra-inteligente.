"""Registro mínimo de eventos de visitantes, sólo con consentimiento explícito."""
import hmac
import os
import re
import time
from collections import defaultdict, deque
from threading import Lock
from urllib.parse import urlparse

from flask import Blueprint, jsonify, request

import mercadolibre_oauth as oauth

visitor_bp = Blueprint("visitor_tracking", __name__)

SESSION_ID = re.compile(r"^[a-f0-9-]{32,36}$")
ALLOWED_EVENTS = {"page_view", "chat_open", "catalog_click", "contact_click"}
_RATE_LOCK = Lock()
_RATE_EVENTS = defaultdict(deque)
_RATE_GLOBAL = deque()
_RATE_WINDOW = 60
_RATE_PER_SESSION = 12
_RATE_GLOBAL_LIMIT = 120
_TABLE_LOCK = Lock()
_TABLE_READY = False


def _clean(value, limit):
    value = str(value or "").strip()
    return value[:limit]


def _rate_limited(session_id):
    """Límite por sesión y global, acotado en memoria y sin confiar en cabeceras IP."""
    now = time.monotonic()
    cutoff = now - _RATE_WINDOW
    with _RATE_LOCK:
        while _RATE_GLOBAL and _RATE_GLOBAL[0] <= cutoff:
            _RATE_GLOBAL.popleft()
        events = _RATE_EVENTS[session_id]
        while events and events[0] <= cutoff:
            events.popleft()
        if len(events) >= _RATE_PER_SESSION or len(_RATE_GLOBAL) >= _RATE_GLOBAL_LIMIT:
            oldest = events[0] if len(events) >= _RATE_PER_SESSION else _RATE_GLOBAL[0]
            return max(1, int(oldest + _RATE_WINDOW - now + 0.999))
        events.append(now)
        _RATE_GLOBAL.append(now)
        if len(_RATE_EVENTS) > 5000:
            for key in list(_RATE_EVENTS):
                while _RATE_EVENTS[key] and _RATE_EVENTS[key][0] <= cutoff:
                    _RATE_EVENTS[key].popleft()
                if not _RATE_EVENTS[key]:
                    _RATE_EVENTS.pop(key, None)
    return 0


def _ensure_visit_table(conn):
    global _TABLE_READY
    if _TABLE_READY:
        return
    with _TABLE_LOCK:
        if _TABLE_READY:
            return
        conn.execute("""
            CREATE TABLE IF NOT EXISTS conexia_visit_events (
                id BIGSERIAL PRIMARY KEY,
                session_id VARCHAR(36) NOT NULL,
                event_type VARCHAR(32) NOT NULL,
                source VARCHAR(80) NOT NULL DEFAULT '',
                medium VARCHAR(80) NOT NULL DEFAULT '',
                campaign VARCHAR(120) NOT NULL DEFAULT '',
                page_path VARCHAR(300) NOT NULL DEFAULT '/',
                referrer_host VARCHAR(180) NOT NULL DEFAULT '',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_conexia_visit_events_created
            ON conexia_visit_events (created_at DESC)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_conexia_visit_events_session
            ON conexia_visit_events (session_id, created_at DESC)
        """)
        _TABLE_READY = True


@visitor_bp.post("/api/visits")
def record_visit_event():
    if request.content_length is not None and request.content_length > 4096:
        return jsonify({"error": "La solicitud supera el tamaño permitido."}), 413
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Solicitud no válida."}), 400
    if payload.get("consent") is not True:
        return jsonify({"error": "Se requiere consentimiento para registrar eventos."}), 403

    session_id = _clean(payload.get("session_id"), 36).lower()
    event_type = _clean(payload.get("event_type"), 32)
    if not SESSION_ID.fullmatch(session_id):
        return jsonify({"error": "Identificador de sesión no válido."}), 400
    if event_type not in ALLOWED_EVENTS:
        return jsonify({"error": "Tipo de evento no permitido."}), 400

    retry_after = _rate_limited(session_id)
    if retry_after:
        response = jsonify({"error": "Se alcanzó el límite de registros. Intentá más tarde."})
        response.headers["Retry-After"] = str(retry_after)
        return response, 429

    page_path = _clean(payload.get("page_path"), 300) or "/"
    if not page_path.startswith("/") or page_path.startswith("//"):
        page_path = "/"

    referrer_host = ""
    raw_referrer = _clean(payload.get("referrer"), 500)
    if raw_referrer:
        try:
            parsed = urlparse(raw_referrer)
            if parsed.scheme in {"http", "https"} and parsed.hostname:
                referrer_host = parsed.hostname[:180].lower()
        except ValueError:
            pass

    values = (
        session_id,
        event_type,
        _clean(payload.get("source"), 80),
        _clean(payload.get("medium"), 80),
        _clean(payload.get("campaign"), 120),
        page_path,
        referrer_host,
    )
    try:
        with oauth._db() as conn:
            _ensure_visit_table(conn)
            # Purga los eventos vencidos en la misma operación de escritura.
            # No requiere cron, servicio adicional ni nueva infraestructura.
            conn.execute("""
                DELETE FROM conexia_visit_events
                WHERE created_at < NOW() - INTERVAL '30 days'
            """)
            conn.execute("""
                INSERT INTO conexia_visit_events
                    (session_id, event_type, source, medium, campaign, page_path, referrer_host)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, values)
    except Exception:
        return jsonify({"error": "No se pudo registrar el evento."}), 503

    return jsonify({"recorded": True}), 201, {"Cache-Control": "no-store"}



@visitor_bp.post("/api/admin/analytics/purge")
def purge_expired_analytics():
    expected = os.environ.get("CONEXIA_ANALYTICS_PURGE_TOKEN", "")
    supplied = request.headers.get("Authorization", "")
    if not expected or not hmac.compare_digest(supplied, "Bearer " + expected):
        return jsonify({"error": "No autorizado."}), 401
    try:
        with oauth._db() as conn:
            _ensure_visit_table(conn)
            cursor = conn.execute("""
                DELETE FROM conexia_visit_events
                WHERE created_at < NOW() - INTERVAL '30 days'
            """)
            deleted = max(0, int(getattr(cursor, "rowcount", 0) or 0))
    except Exception:
        return jsonify({"error": "No se pudo ejecutar la purga."}), 503
    return jsonify({"ok": True, "deleted": deleted, "retention_days": 30}), 200, {
        "Cache-Control": "no-store"
    }


def register_visitor_tracking_routes(app):
    app.register_blueprint(visitor_bp)
