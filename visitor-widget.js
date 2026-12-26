(() => {
  const API_BASE = "https://compra-inteligente-catalog-api-z24f.onrender.com";
  const SESSION_KEY = "conexia_visit_session";
  const CONSENT_KEY = "conexia_tracking_consent_v1";
  const CONTACT_CHANNELS = window.CONEXIA_CONTACT_CHANNELS || {};

  function createSessionId() {
    return typeof crypto !== "undefined" && crypto.randomUUID
      ? crypto.randomUUID()
      : "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, char => {
          const random = Math.random() * 16 | 0;
          return (char === "x" ? random : (random & 3 | 8)).toString(16);
        });
  }

  // El chat usa un identificador sólo en memoria. El identificador analítico
  // se crea recién cuando la persona acepta el seguimiento.
  const chatSessionId = createSessionId();
  let trackingSessionId = null;
  const pendingTrackingRequests = new Set();
  const params = new URLSearchParams(window.location.search);
  let trackingConsent = false;
  try {
    trackingConsent = localStorage.getItem(CONSENT_KEY) === "accepted";
  } catch {
    trackingConsent = false;
  }

  const attribution = {
    get session_id() { return trackingSessionId; },
    source: params.get("utm_source") || "",
    medium: params.get("utm_medium") || "",
    campaign: params.get("utm_campaign") || "",
    page_path: window.location.pathname || "/",
    referrer: document.referrer || ""
  };

  function track(eventType) {
    if (!trackingConsent) return;
    if (!trackingSessionId) trackingSessionId = createSessionId();
    const controller = new AbortController();
    pendingTrackingRequests.add(controller);
    fetch(API_BASE + "/api/visits", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...attribution, event_type: eventType, consent: true }),
      keepalive: true,
      signal: controller.signal
    }).catch(() => {}).finally(() => pendingTrackingRequests.delete(controller));
  }

  const style = document.createElement("link");
  style.rel = "stylesheet";
  style.href = "visitor-widget.css";
  document.head.appendChild(style);

  const root = document.createElement("div");
  root.className = "conexia-assistant";
  root.innerHTML = `
    <section class="conexia-assistant-consent" role="dialog" aria-label="Preferencias de privacidad" hidden>
      <strong>Tu privacidad importa</strong>
      <p>Con tu permiso, registramos visitas y clics de forma seudónima para medir cómo se usa CONEXIA. No registramos el texto del chat ni datos de contacto.</p>
      <a href="informacion.html#privacidad" target="_blank" rel="noopener noreferrer">Leer política de privacidad</a>
      <div class="conexia-consent-actions">
        <button class="conexia-consent-accept" type="button">Aceptar seguimiento</button>
        <button class="conexia-consent-reject" type="button">Rechazar</button>
      </div>
    </section>
    <section class="conexia-assistant-panel" id="conexia-assistant-panel" hidden aria-label="Asistente de compras">
      <div class="conexia-assistant-head">
        <span class="conexia-assistant-avatar" aria-hidden="true">L</span>
        <div><strong>LLOS · CONEXIA</strong><small>Asistente de compras</small></div>
        <button class="conexia-assistant-close" type="button" aria-label="Cerrar">×</button>
      </div>
      <div class="conexia-assistant-messages" role="log" aria-live="polite"></div>
      <form class="conexia-assistant-form">
        <input class="conexia-assistant-input" type="text" maxlength="1800" placeholder="¿Qué estás buscando?" aria-label="Tu mensaje" required>
        <button class="conexia-assistant-send" type="submit" aria-label="Enviar">➤</button>
      </form>
      <p class="conexia-assistant-note">No compartas contraseñas, claves ni datos bancarios.</p>
      <button class="conexia-privacy-settings" type="button">Preferencias de privacidad</button>
      <a class="conexia-assistant-action" href="#catalogo">Ver catálogo <span>→</span></a>
    </section>
    <button class="conexia-assistant-launcher" type="button" aria-expanded="false" aria-controls="conexia-assistant-panel">
      <span aria-hidden="true">✦</span><span>¿Te ayudo?</span>
    </button>`;
  document.body.appendChild(root);

  const consentPanel = root.querySelector(".conexia-assistant-consent");
  const consentAccept = root.querySelector(".conexia-consent-accept");
  const consentReject = root.querySelector(".conexia-consent-reject");
  const privacySettings = root.querySelector(".conexia-privacy-settings");
  const panel = root.querySelector(".conexia-assistant-panel");
  const launcher = root.querySelector(".conexia-assistant-launcher");
  const close = root.querySelector(".conexia-assistant-close");
  const form = root.querySelector(".conexia-assistant-form");
  const input = root.querySelector(".conexia-assistant-input");
  const send = root.querySelector(".conexia-assistant-send");
  const messagesNode = root.querySelector(".conexia-assistant-messages");
  const catalogAction = root.querySelector(".conexia-assistant-action");

  if (!trackingConsent) {
    let existingChoice = null;
    try { existingChoice = localStorage.getItem(CONSENT_KEY); } catch {}
    if (existingChoice !== "rejected") consentPanel.hidden = false;
  }

  function saveConsent(value) {
    trackingConsent = value === "accepted";
    if (!trackingConsent) {
      trackingSessionId = null;
      pendingTrackingRequests.forEach(controller => controller.abort());
      pendingTrackingRequests.clear();
    }
    try { localStorage.setItem(CONSENT_KEY, value); } catch {}
    consentPanel.hidden = true;
    if (trackingConsent) {
      trackingSessionId = createSessionId();
      track("page_view");
    }
  }

  consentAccept.addEventListener("click", () => saveConsent("accepted"));
  consentReject.addEventListener("click", () => saveConsent("rejected"));
  privacySettings.addEventListener("click", () => {
    consentPanel.hidden = false;
    consentPanel.querySelector("strong").textContent = "Preferencias de privacidad";
  });

  const history = [{
    role: "assistant",
    content: "¡Hola! Soy LLOS, el asistente de compras de CONEXIA. ¿Qué producto estás buscando o qué necesitás resolver?"
  }];

  function addMessage(role, content) {
    const bubble = document.createElement("div");
    bubble.className = "conexia-chat-bubble " + (role === "user" ? "is-user" : "is-assistant");
    bubble.textContent = content;
    messagesNode.appendChild(bubble);
    messagesNode.scrollTop = messagesNode.scrollHeight;
  }

  addMessage("assistant", history[0].content);

  async function sendMessage(message) {
    history.push({ role: "user", content: message });
    addMessage("user", message);
    input.value = "";
    input.disabled = true;
    send.disabled = true;
    send.textContent = "…";
    try {
      const response = await fetch(API_BASE + "/api/llos/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: chatSessionId, messages: history.slice(-8) })
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || !data.ok || typeof data.respuesta !== "string") {
        throw new Error(data.error || "No pude responder en este momento. Intentá nuevamente.");
      }
      history.push({ role: "assistant", content: data.respuesta });
      if (history.length > 8) history.splice(1, history.length - 8);
      addMessage("assistant", data.respuesta);
    } catch (error) {
      addMessage("assistant", error.message || "No pude conectar con LLOS. Probá de nuevo en un momento.");
      history.pop();
    } finally {
      input.disabled = false;
      send.disabled = false;
      send.textContent = "➤";
      input.focus();
    }
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    const message = input.value.trim();
    if (message && !input.disabled) sendMessage(message);
  });

  function setOpen(open, trackManualOpen = false) {
    panel.hidden = !open;
    launcher.setAttribute("aria-expanded", String(open));
    if (open) {
      if (trackManualOpen) track("chat_open");
      input.focus();
    }
  }

  launcher.addEventListener("click", () => {
    const opening = panel.hidden;
    setOpen(opening, opening);
  });
  // La bienvenida automática no cuenta como una apertura iniciada por el visitante.
  window.setTimeout(() => setOpen(true), 1200);
  close.addEventListener("click", () => setOpen(false));
  catalogAction.addEventListener("click", () => {
    track("catalog_click");
    setOpen(false);
  });

  const contactLinks = [
    ["messenger", CONTACT_CHANNELS.messenger],
    ["instagram", CONTACT_CHANNELS.instagram]
  ].filter(([, url]) => typeof url === "string" && /^https:\/\//i.test(url));

  contactLinks.forEach(([channel, url]) => {
    const link = document.createElement("a");
    link.className = "conexia-assistant-contact";
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = channel === "messenger" ? "Continuar por Messenger" : "Continuar por Instagram";
    link.addEventListener("click", () => track("contact_click"));
    root.querySelector(".conexia-assistant-note").after(link);
  });

  if (trackingConsent) {
    trackingSessionId = createSessionId();
    track("page_view");
  }
})();
