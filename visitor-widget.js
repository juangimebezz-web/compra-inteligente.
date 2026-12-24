(() => {
  const API_BASE = "https://compra-inteligente-catalog-api-z24f.onrender.com";
  const SESSION_KEY = "conexia_visit_session";
  const CONTACT_CHANNELS = window.CONEXIA_CONTACT_CHANNELS || {};

  function getSessionId() {
    try {
      let id = sessionStorage.getItem(SESSION_KEY);
      if (!id) {
        id = typeof crypto !== "undefined" && crypto.randomUUID
          ? crypto.randomUUID()
          : "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, char => {
              const random = Math.random() * 16 | 0;
              return (char === "x" ? random : (random & 3 | 8)).toString(16);
            });
        sessionStorage.setItem(SESSION_KEY, id);
      }
      return id;
    } catch {
      return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, char => {
        const random = Math.random() * 16 | 0;
        return (char === "x" ? random : (random & 3 | 8)).toString(16);
      });
    }
  }

  const sessionId = getSessionId();
  const params = new URLSearchParams(window.location.search);
  const attribution = {
    session_id: sessionId,
    source: params.get("utm_source") || "",
    medium: params.get("utm_medium") || "",
    campaign: params.get("utm_campaign") || "",
    page_path: window.location.pathname || "/",
    referrer: document.referrer || ""
  };

  function track(eventType) {
    const body = JSON.stringify({ ...attribution, event_type: eventType });
    if (navigator.sendBeacon) {
      const blob = new Blob([body], { type: "application/json" });
      navigator.sendBeacon(API_BASE + "/api/visits", blob);
      return;
    }
    fetch(API_BASE + "/api/visits", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      keepalive: true
    }).catch(() => {});
  }

  track("page_view");

  const style = document.createElement("link");
  style.rel = "stylesheet";
  style.href = "visitor-widget.css";
  document.head.appendChild(style);

  const root = document.createElement("div");
  root.className = "conexia-assistant";
  root.innerHTML = `
    <section class="conexia-assistant-panel" id="conexia-assistant-panel" hidden aria-label="Asistente de Conexia">
      <div class="conexia-assistant-head">
        <span class="conexia-assistant-avatar" aria-hidden="true">C</span>
        <div><strong>Conexia</strong><small>Asistente de compras</small></div>
        <button class="conexia-assistant-close" type="button" aria-label="Cerrar">×</button>
      </div>
      <div class="conexia-assistant-message">
        <strong>¡Hola! 👋</strong>
        <p>¿Qué estás buscando? Puedo ayudarte a descubrir productos y comparar opciones.</p>
      </div>
      <a class="conexia-assistant-action" href="#catalogo">Buscar un producto <span>→</span></a>
      <p class="conexia-assistant-note">Estamos preparando la atención directa con LLOS por los canales oficiales de Conexia.</p>
    </section>
    <button class="conexia-assistant-launcher" type="button" aria-expanded="false" aria-controls="conexia-assistant-panel">
      <span aria-hidden="true">✦</span><span>¿Te ayudo?</span>
    </button>`;
  document.body.appendChild(root);

  const panel = root.querySelector(".conexia-assistant-panel");
  const launcher = root.querySelector(".conexia-assistant-launcher");
  const close = root.querySelector(".conexia-assistant-close");
  const catalogAction = root.querySelector(".conexia-assistant-action");

  function setOpen(open) {
    panel.hidden = !open;
    launcher.setAttribute("aria-expanded", String(open));
    if (open) track("chat_open");
  }

  launcher.addEventListener("click", () => setOpen(panel.hidden));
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
    link.textContent = channel === "messenger" ? "Hablar por Messenger" : "Hablar por Instagram";
    link.addEventListener("click", () => track("contact_click"));
    root.querySelector(".conexia-assistant-note").before(link);
  });
})();
