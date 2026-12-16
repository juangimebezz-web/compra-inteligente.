"""Secure server-side OAuth integration for Mercado Libre Argentina.

Required Render environment variables:
  ML_APP_ID, ML_CLIENT_SECRET, ML_REDIRECT_URI,
  DATABASE_URL, TOKEN_ENCRYPTION_KEY, FLASK_SECRET_KEY,
  OAUTH_ADMIN_USERNAME, OAUTH_ADMIN_PASSWORD.
"""
import base64
import hashlib
import os
import secrets
import threading
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import psycopg
import requests
from cryptography.fernet import Fernet, InvalidToken
from flask import Blueprint, current_app, redirect, request, session

oauth_bp = Blueprint("mercadolibre_oauth", __name__)
ML_AUTH_URL = "https://auth.mercadolibre.com.ar/authorization"
ML_TOKEN_URL = "https://api.mercadolibre.com/oauth/token"
_refresh_lock = threading.Lock()
REFRESH_EARLY_SECONDS = 300


def _required_env(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Falta configurar la variable {name}.")
    return value


def _admin_authorized():
    """Accept an authenticated server-side admin session or legacy Basic auth."""
    if session.get("admin_authenticated") is True:
        return True
    auth = request.authorization
    try:
        expected_user = _required_env("OAUTH_ADMIN_USERNAME")
        expected_password = _required_env("OAUTH_ADMIN_PASSWORD")
    except RuntimeError:
        return None
    return bool(
        auth
        and secrets.compare_digest(auth.username or "", expected_user)
        and secrets.compare_digest(auth.password or "", expected_password)
    )


def _admin_response():
    authorized = _admin_authorized()
    if authorized is None:
        return ({"error": "La protección administrativa no está configurada."}, 503, {"Cache-Control": "no-store"})
    if not authorized:
        return ("Autenticación administrativa requerida.", 401, {
            "WWW-Authenticate": 'Basic realm="Comprá Inteligente OAuth"',
            "Cache-Control": "no-store",
        })
    return None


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


def _validated_token_payload(payload):
    if not isinstance(payload, dict):
        raise ValueError("Mercado Libre devolvió una respuesta de token no válida.")
    access_token = payload.get("access_token")
    refresh_token = payload.get("refresh_token")
    try:
        expires_in = int(payload.get("expires_in") or 0)
    except (TypeError, ValueError):
        expires_in = 0
    if not isinstance(access_token, str) or not access_token:
        raise ValueError("Mercado Libre no devolvió un access token válido.")
    if not isinstance(refresh_token, str) or not refresh_token:
        raise ValueError("Mercado Libre no devolvió un refresh token válido.")
    if expires_in <= 0:
        raise ValueError("Mercado Libre devolvió una duración de token no válida.")
    return access_token, refresh_token, expires_in


def _save_tokens(payload):
    access_token, refresh_token, expires_in = _validated_token_payload(payload)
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
            _encrypt(access_token),
            _encrypt(refresh_token),
            payload.get("token_type") or "Bearer",
            payload.get("scope"),
            payload.get("user_id"),
            expires_at,
        ))


def get_access_token(force_refresh=False, rejected_access_token=None):
    """Return a usable token; avoid duplicate refreshes after another request rotated it."""
    try:
        with _refresh_lock:
            with _db() as conn:
                _ensure_table(conn)
                row = conn.execute("""
                    SELECT access_token_enc, refresh_token_enc, expires_at
                    FROM mercadolibre_oauth_tokens WHERE id = 1
                    FOR UPDATE
                """).fetchone()
                if not row:
                    raise RuntimeError("La cuenta de Mercado Libre todavía no está conectada.")

                access_token_enc, refresh_token_enc, expires_at = row
                now = datetime.now(timezone.utc)
                current_access_token = _decrypt(access_token_enc)
                if force_refresh and rejected_access_token and current_access_token != rejected_access_token:
                    # Another request already rotated the rejected token while this one waited.
                    return current_access_token
                if not force_refresh and expires_at > now + timedelta(seconds=REFRESH_EARLY_SECONDS):
                    return current_access_token

                response = requests.post(ML_TOKEN_URL, data={
                    "grant_type": "refresh_token",
                    "client_id": _required_env("ML_APP_ID"),
                    "client_secret": _required_env("ML_CLIENT_SECRET"),
                    "refresh_token": _decrypt(refresh_token_enc),
                }, headers={"Accept": "application/json"}, timeout=20)
                response.raise_for_status()
                payload = response.json()
                new_access_token, new_refresh_token, expires_in = _validated_token_payload(payload)

                # Keep the database row locked until the one-time refresh token rotation commits.
                conn.execute("""
                    UPDATE mercadolibre_oauth_tokens
                    SET access_token_enc = %s, refresh_token_enc = %s,
                        token_type = %s, scope = %s, user_id = %s,
                        expires_at = %s, updated_at = NOW()
                    WHERE id = 1
                """, (
                    _encrypt(new_access_token),
                    _encrypt(new_refresh_token),
                    payload.get("token_type") or "Bearer",
                    payload.get("scope"),
                    payload.get("user_id"),
                    now + timedelta(seconds=expires_in),
                ))
                return new_access_token
    except requests.RequestException as exc:
        raise RuntimeError("No se pudo renovar el acceso a Mercado Libre.") from exc
    except (psycopg.Error, InvalidToken, UnicodeError, ValueError) as exc:
        raise RuntimeError("No se pudo recuperar de forma segura el acceso a Mercado Libre.") from exc


def refresh_access_token():
    """Compatibility wrapper for callers that explicitly require token rotation."""
    return get_access_token(force_refresh=True)


@oauth_bp.get("/oauth/mercadolibre/start")
def start_oauth():
    admin_error = _admin_response()
    if admin_error:
        return admin_error
    try:
        app_id = _required_env("ML_APP_ID")
        redirect_uri = _required_env("ML_REDIRECT_URI")
    except RuntimeError:
        return {"error": "Falta completar la configuración de Mercado Libre."}, 503, {"Cache-Control": "no-store"}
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
    returned_state = request.args.get("state", "")
    expected_state = session.pop("ml_oauth_state", "")
    verifier = session.pop("ml_pkce_verifier", "")
    if not expected_state or not verifier or not secrets.compare_digest(returned_state, expected_state):
        return "No se pudo validar la autorización. Iniciá la conexión nuevamente.", 400

    if request.args.get("error"):
        return "Mercado Libre no autorizó la conexión. Volvé a Comprá Inteligente e intentá nuevamente.", 400

    code = request.args.get("code")
    if not code:
        return "Mercado Libre no devolvió el código de autorización.", 400

    try:
        response = requests.post(ML_TOKEN_URL, data={
            "grant_type": "authorization_code",
            "client_id": _required_env("ML_APP_ID"),
            "client_secret": _required_env("ML_CLIENT_SECRET"),
            "code": code,
            "redirect_uri": _required_env("ML_REDIRECT_URI"),
            "code_verifier": verifier,
        }, headers={"Accept": "application/json"}, timeout=20)
        response.raise_for_status()
        _save_tokens(response.json())
    except (requests.RequestException, ValueError, RuntimeError, psycopg.Error, InvalidToken, UnicodeError):
        current_app.logger.warning(
            "Mercado Libre OAuth exchange or secure token persistence failed.",
        )
        return "No se pudo completar y guardar la conexión con Mercado Libre. Revisá la configuración e intentá nuevamente.", 502

    return (
        "<!doctype html><html lang='es'><meta charset='utf-8'>"
        "<meta name='referrer' content='no-referrer'>"
        "<title>Comprá Inteligente</title>"
        "<body><h1>Cuenta de Mercado Libre conectada</h1>"
        "<p>La autorización se guardó de forma segura. Ya podés cerrar esta ventana.</p>"
        "</body></html>",
        200,
        {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"},
    )


@oauth_bp.get("/oauth/mercadolibre/status")
def oauth_status():
    admin_error = _admin_response()
    if admin_error:
        return admin_error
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
    }, 200, {"Cache-Control": "no-store"}


def register_oauth_routes(app):
    app.config.update(
        SECRET_KEY=_required_env("FLASK_SECRET_KEY"),
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="None",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    )
    app.register_blueprint(oauth_bp)
