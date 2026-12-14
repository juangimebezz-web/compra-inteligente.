"""Secure server-side OAuth integration for Mercado Libre Argentina.

Required Render environment variables:
  ML_APP_ID, ML_CLIENT_SECRET, ML_REDIRECT_URI,
  DATABASE_URL, TOKEN_ENCRYPTION_KEY, FLASK_SECRET_KEY.
"""
import base64
import hashlib
import os
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import psycopg
import requests
from cryptography.fernet import Fernet
from flask import Blueprint, current_app, redirect, request, session

oauth_bp = Blueprint("mercadolibre_oauth", __name__)
ML_AUTH_URL = "https://auth.mercadolibre.com.ar/authorization"
ML_TOKEN_URL = "https://api.mercadolibre.com/oauth/token"
_refresh_lock = threading.Lock()


def _required_env(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Falta configurar la variable {name}.")
    return value


def _admin_authorized():
    auth = request.authorization
    expected_user = _required_env("OAUTH_ADMIN_USERNAME")
    expected_password = _required_env("OAUTH_ADMIN_PASSWORD")
    return bool(
        auth
        and secrets.compare_digest(auth.username or "", expected_user)
        and secrets.compare_digest(auth.password or "", expected_password)
    )


def _unauthorized():
    return ("Autenticación administrativa requerida.", 401, {
        "WWW-Authenticate": 'Basic realm="Comprá Inteligente OAuth"',
        "Cache-Control": "no-store",
    })


def _db():
    return psycopg.connect(_required_env("DATABASE_URL"))


def _cipher():
    return Fernet(_required_env("TOKEN_ENCRYPTION_KEY").encode("ascii"))


def _encrypt(value):
    return _cipher().encrypt(value.encode("utf-8")).decode("ascii")


def _decrypt(value):
    return _cipher().decrypt(value.encode("ascii")).decode("utf-8")


def _ensure_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS mercadolibre_oauth_tokens (
            id SMALLINT PRIMARY KEY CHECK (id = 1),
            access_token_enc TEXT NOT NULL,
            refresh_token_enc TEXT NOT NULL,
            token_type TEXT NOT NULL DEFAULT 'Bearer',
            scope TEXT,
            user_id BIGINT,
            expires_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """)


def _save_tokens(payload):
    expires_in = int(payload.get("expires_in") or 0)
    if not payload.get("access_token") or not payload.get("refresh_token") or expires_in <= 0:
        raise ValueError("Mercado Libre devolvió una respuesta de token incompleta.")
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
    with _db() as conn:
        _ensure_table(conn)
        conn.execute("""
            INSERT INTO mercadolibre_oauth_tokens
                (id, access_token_enc, refresh_token_enc, token_type, scope, user_id, expires_at, updated_at)
            VALUES (1, %s, %s, %s, %s, %s, %s, NOW())
            ON CONFLICT (id) DO UPDATE SET
                access_token_enc = EXCLUDED.access_token_enc,
                refresh_token_enc = EXCLUDED.refresh_token_enc,
                token_type = EXCLUDED.token_type,
                scope = EXCLUDED.scope,
                user_id = EXCLUDED.user_id,
                expires_at = EXCLUDED.expires_at,
                updated_at = NOW()
        """, (
            _encrypt(payload["access_token"]),
            _encrypt(payload["refresh_token"]),
            payload.get("token_type") or "Bearer",
            payload.get("scope"),
            payload.get("user_id"),
            expires_at,
        ))


def refresh_access_token():
    """Refresh and atomically replace the one-time refresh token."""
    with _refresh_lock:
        with _db() as conn:
            _ensure_table(conn)
            row = conn.execute("""
                SELECT refresh_token_enc, expires_at
                FROM mercadolibre_oauth_tokens WHERE id = 1
                FOR UPDATE
            """).fetchone()
            if not row:
                raise RuntimeError("La cuenta de Mercado Libre todavía no está conectada.")
            refresh_token = _decrypt(row[0])
            response = requests.post(ML_TOKEN_URL, data={
                "grant_type": "refresh_token",
                "client_id": _required_env("ML_APP_ID"),
                "client_secret": _required_env("ML_CLIENT_SECRET"),
                "refresh_token": refresh_token,
            }, headers={"Accept": "application/json"}, timeout=20)
            response.raise_for_status()
            payload = response.json()
            expires_in = int(payload.get("expires_in") or 0)
            if not payload.get("access_token") or not payload.get("refresh_token") or expires_in <= 0:
                raise RuntimeError("Mercado Libre devolvió una renovación incompleta.")
            conn.execute("""
                UPDATE mercadolibre_oauth_tokens
                SET access_token_enc = %s, refresh_token_enc = %s,
                    token_type = %s, scope = %s, user_id = %s,
                    expires_at = %s, updated_at = NOW()
                WHERE id = 1
            """, (
                _encrypt(payload["access_token"]),
                _encrypt(payload["refresh_token"]),
                payload.get("token_type") or "Bearer",
                payload.get("scope"),
                payload.get("user_id"),
                datetime.now(timezone.utc) + timedelta(seconds=expires_in),
            ))
            return payload["access_token"]


@oauth_bp.get("/oauth/mercadolibre/start")
def start_oauth():
    if not _admin_authorized():
        return _unauthorized()
    app_id = _required_env("ML_APP_ID")
    redirect_uri = _required_env("ML_REDIRECT_URI")
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).rstrip(b"=").decode("ascii")
    state = secrets.token_urlsafe(32)
    session["ml_oauth_state"] = state
    session["ml_pkce_verifier"] = verifier
    params = {
        "response_type": "code",
        "client_id": app_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "scope": os.getenv("ML_OAUTH_SCOPE", "offline_access read"),
    }
    return redirect(f"{ML_AUTH_URL}?{urlencode(params)}", code=302)


@oauth_bp.get("/oauth/mercadolibre/callback")
def oauth_callback():
    error = request.args.get("error")
    if error:
        return "Mercado Libre no autorizó la conexión. Volvé a Comprá Inteligente e intentá nuevamente.", 400

    returned_state = request.args.get("state", "")
    expected_state = session.pop("ml_oauth_state", "")
    verifier = session.pop("ml_pkce_verifier", "")
    if not expected_state or not verifier or not secrets.compare_digest(returned_state, expected_state):
        return "No se pudo validar la autorización. Iniciá la conexión nuevamente.", 400

    code = request.args.get("code")
    if not code:
        return "Mercado Libre no devolvió el código de autorización.", 400

    response = requests.post(ML_TOKEN_URL, data={
        "grant_type": "authorization_code",
        "client_id": _required_env("ML_APP_ID"),
        "client_secret": _required_env("ML_CLIENT_SECRET"),
        "code": code,
        "redirect_uri": _required_env("ML_REDIRECT_URI"),
        "code_verifier": verifier,
    }, headers={"Accept": "application/json"}, timeout=20)
    if not response.ok:
        current_app.logger.warning("Mercado Libre OAuth token exchange failed: HTTP %s", response.status_code)
        return "No se pudo completar la conexión con Mercado Libre. Revisá la configuración y volvé a intentar.", 502

    try:
        _save_tokens(response.json())
    except (ValueError, RuntimeError, psycopg.Error):
        current_app.logger.exception("No se pudieron guardar de forma segura los tokens de Mercado Libre.")
        return "La autorización llegó, pero no pudimos guardar la conexión de forma segura.", 503

    return (
        "<!doctype html><html lang='es'><meta charset='utf-8'>"
        "<title>Comprá Inteligente</title>"
        "<body><h1>Cuenta de Mercado Libre conectada</h1>"
        "<p>La autorización se guardó de forma segura. Ya podés cerrar esta ventana.</p>"
        "</body></html>",
        200,
        {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"},
    )


@oauth_bp.get("/oauth/mercadolibre/status")
def oauth_status():
    if not _admin_authorized():
        return _unauthorized()
    try:
        with _db() as conn:
            _ensure_table(conn)
            row = conn.execute(
                "SELECT user_id, expires_at FROM mercadolibre_oauth_tokens WHERE id = 1"
            ).fetchone()
    except (RuntimeError, psycopg.Error):
        return {"configured": False, "connected": False}, 503
    return {
        "configured": True,
        "connected": row is not None,
        "user_id": row[0] if row else None,
        "access_token_expires_at": row[1].isoformat() if row else None,
    }


def register_oauth_routes(app):
    app.config.update(
        SECRET_KEY=_required_env("FLASK_SECRET_KEY"),
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    app.register_blueprint(oauth_bp)
