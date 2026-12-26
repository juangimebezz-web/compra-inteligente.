"""Proxy server-to-server hacia el chat público aislado de LLOS."""
import os
import re
from urllib.parse import urlparse

import requests
from flask import Blueprint, jsonify, request

llos_chat_proxy_bp = Blueprint("llos_chat_proxy", __name__)
_SESSION_RE = re.compile(r"^[a-f0-9-]{32,36}$")
_LLOS_HOSTS = {"llos-personal.onrender.com", "llos-conexia-preview.onrender.com"}
_LLOS_PATH = "/api/public/conexia-chat"


@llos_chat_proxy_bp.post("/api/llos/chat")
def proxy_llos_chat():
    if request.content_length is not None and request.content_length > 12000:
        return jsonify(error="La conversación supera el tamaño permitido."), 413

    endpoint = os.environ.get(
        "LLOS_PUBLIC_CHAT_URL",
        "https://llos-personal.onrender.com/api/public/conexia-chat",
    ).strip()
    token = os.environ.get("LLOS_PUBLIC_CHAT_TOKEN", "").strip()
    try:
        parsed = urlparse(endpoint)
        endpoint_ok = (
            parsed.scheme == "https"
            and parsed.hostname in _LLOS_HOSTS
            and parsed.path == _LLOS_PATH
            and parsed.port in (None, 443)
            and not parsed.username
            and not parsed.password
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        endpoint_ok = False
    if not endpoint_ok or not token:
        return jsonify(error="La atención automática todavía no está configurada."), 503

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Solicitud no válida."), 400
    session_id = data.get("session_id")
    messages = data.get("messages")
    if not isinstance(session_id, str) or not _SESSION_RE.fullmatch(session_id):
        return jsonify(error="Sesión de visitante no válida."), 400
    if not isinstance(messages, list) or not 1 <= len(messages) <= 8:
        return jsonify(error="La conversación no es válida."), 400

    user_messages = []
    total = 0
    for item in messages:
        if not isinstance(item, dict) or item.get("role") not in ("user", "assistant"):
            return jsonify(error="Formato de conversación no válido."), 400
        text = item.get("content")
        if not isinstance(text, str) or not text.strip() or len(text) > 1800:
            return jsonify(error="Mensaje no válido."), 400
        total += len(text)
        if total > 6000:
            return jsonify(error="La conversación supera el límite permitido."), 413
        if item["role"] == "user":
            user_messages.append(text.strip())
    if messages[-1].get("role") != "user" or not user_messages:
        return jsonify(error="El último mensaje debe ser del visitante."), 400

    # Sólo reenviamos mensajes escritos por el visitante. El historial de
    # respuestas assistant del navegador no es confiable y se descarta.
    payload = {
        "session_id": session_id,
        "messages": [{"role": "user", "content": item} for item in user_messages[-4:]],
    }

    try:
        response = requests.post(
            endpoint,
            json=payload,
            headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
            timeout=40,
        )
        try:
            result = response.json()
        except ValueError:
            result = {}
        if response.status_code == 429:
            return jsonify(error=result.get("error", "Esperá antes de enviar otro mensaje.")), 429
        if response.status_code >= 400:
            return jsonify(error=result.get("error", "LLOS no pudo responder en este momento.")), response.status_code
        answer = result.get("respuesta")
        if result.get("ok") is not True or not isinstance(answer, str) or not answer.strip():
            return jsonify(error="LLOS devolvió una respuesta no válida."), 502
        return jsonify(ok=True, respuesta=answer[:5000]), 200, {"Cache-Control": "no-store"}
    except requests.Timeout:
        return jsonify(error="LLOS está tardando demasiado. Intentá nuevamente."), 504
    except requests.RequestException:
        return jsonify(error="No se pudo conectar con LLOS."), 502


def register_llos_chat_proxy(app):
    app.register_blueprint(llos_chat_proxy_bp)
