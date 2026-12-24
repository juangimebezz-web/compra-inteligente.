import re
from urllib.parse import urlparse

from flask import Blueprint, jsonify, request

import mercadolibre_oauth as oauth

visitor_bp = Blueprint("visitor_tracking", __name__)

SESSION_ID = re.compile(r"^[a-f0-9-]{32,36}$")
ALLOWED_EVENTS = {"page_view", "chat_open", "catalog_click", "contact_click"}


def _ensure_visit_table(conn):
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


def _clean(value, limit):
    value = str(value or "").strip()
    return value[:limit]


@visitor_bp.post("/api/visits")
def record_visit_event():
    payload = request.get_json(silent=True) or {}
    session_id = _clean(payload.get("session_id"), 36).lower()
    event_type = _clean(payload.get("event_type"), 32)
    if not SESSION_ID.fullmatch(session_id):
        return jsonify({"error": "Identificador de sesión no válido."}), 400
    if event_type not in ALLOWED_EVENTS:
        return jsonify({"error": "Tipo de evento no permitido."}), 400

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
            conn.execute("""
                INSERT INTO conexia_visit_events
                    (session_id, event_type, source, medium, campaign, page_path, referrer_host)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, values)
    except Exception:
        return jsonify({"error": "No se pudo registrar el evento."}), 503

    return jsonify({"recorded": True}), 201, {"Cache-Control": "no-store"}


def register_visitor_tracking_routes(app):
    app.register_blueprint(visitor_bp)
