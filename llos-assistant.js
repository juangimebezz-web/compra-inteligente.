(() => {
  "use strict";
  const style = document.createElement("style");
  style.textContent = `
    .llos-advisor{max-width:1444px;margin:22px auto;padding:28px;background:linear-gradient(125deg,#073b70,#0757cf);border-radius:16px;color:#fff;box-shadow:0 12px 32px #073b7020}
    .llos-advisor-head{display:flex;gap:14px;align-items:center;margin-bottom:18px}
    .llos-advisor-avatar{width:48px;height:48px;display:grid;place-items:center;border-radius:15px;background:#ffe600;color:#073b70;font-size:25px;font-weight:900}
    .llos-advisor h2{margin:0;color:#fff;font-size:clamp(21px,3vw,28px)}
    .llos-advisor-head p{margin:5px 0 0;color:#dceaff;font-size:13px}
    .llos-advisor-form{display:grid;grid-template-columns:minmax(0,1fr) 190px auto;gap:10px}
    .llos-advisor input{min-width:0;height:48px;border:1px solid #d8e5f8;border-radius:9px;padding:0 14px;font:inherit;font-size:14px;color:#172b4d;background:#fff}
    .llos-advisor button{height:48px;border:0;border-radius:9px;padding:0 20px;background:#ffe600;color:#172b4d;font-weight:850;font-size:14px;cursor:pointer}
    .llos-advisor button:hover{background:#f5dc00}
    .llos-advisor-hints{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
    .llos-advisor-hints button{height:auto;padding:8px 11px;border:1px solid #ffffff55;background:#ffffff18;color:#fff;font-size:11px;font-weight:650}
    .llos-advisor-answer{margin-top:18px;padding:16px;background:#fff;color:#172b4d;border-radius:12px}
    .llos-advisor-answer[hidden]{display:none}
    .llos-advisor-answer h3{margin:0 0 6px;font-size:17px}
    .llos-advisor-answer p{margin:6px 0;color:#536579;font-size:13px;line-height:1.55}
    .llos-advisor-cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-top:13px}
    .llos-advisor-card{border:1px solid #e2e8f0;border-radius:10px;padding:12px;min-width:0}\n    .llos-advisor-card img{display:block;width:100%;height:150px;object-fit:contain;background:#fff;border-radius:7px;margin-bottom:10px}
    .llos-advisor-card strong{display:block;font-size:13px;line-height:1.35}
    .llos-advisor-card small{display:block;margin:7px 0;color:#0757cf;font-weight:800}
    .llos-advisor-card a{display:inline-block;margin-top:5px;padding:9px 12px;background:#ffe600;color:#172b4d;border-radius:99px;font-size:11px;font-weight:850}
    .llos-advisor-note{font-size:10px!important;color:#718096!important;margin-top:13px!important}
    @media(max-width:700px){.llos-advisor{margin:16px 12px;padding:19px}.llos-advisor-form{grid-template-columns:1fr 1fr}.llos-advisor-form input:first-child{grid-column:1/-1}.llos-advisor-form button{grid-column:1/-1}.llos-advisor-cards{grid-template-columns:1fr}}
  `;
  document.head.appendChild(style);

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  }
  function normalize(value) {
    return String(value || "").toLocaleLowerCase("es-AR").normalize("NFD")
      .replace(/[\u0300-\u036f]/g,"").replace(/[^a-z0-9]+/g," ").trim();
  }
  function validAffiliate(url) {
    try {
      const u = new URL(url);
      return u.protocol === "https:" && (u.hostname === "meli.la" || u.hostname === "mercadolibre.com.ar" || u.hostname.endsWith(".mercadolibre.com.ar"));
    } catch { return false; }
  }
  function money(value) {
    return new Intl.NumberFormat("es-AR",{style:"currency",currency:"ARS",maximumFractionDigits:0}).format(value);
  }

  function mount() {
    if (document.getElementById("llos-advisor")) return;
    const hero = document.querySelector(".hero-banner");
    if (!hero) return;
    const section = document.createElement("section");
    section.className = "llos-advisor";
    section.id = "llos-advisor";
    section.innerHTML = `
      <div class="llos-advisor-head">
        <div class="llos-advisor-avatar" aria-hidden="true">✦</div>
        <div><h2>Hablá con LLOS, tu asesor de compras</h2><p>Contame qué necesitás y te ayudo a encontrar opciones de nuestro catálogo.</p></div>
      </div>
      <form class="llos-advisor-form" id="llos-advisor-form">
        <input id="llos-need" type="search" maxlength="180" placeholder="Ej.: necesito un ventilador para mi habitación" aria-label="Qué producto necesitás" required>
        <input id="llos-budget" type="number" min="1" step="1" inputmode="numeric" placeholder="Presupuesto máximo ($)" aria-label="Presupuesto máximo en pesos">
        <button type="submit">Consultar a LLOS ↗</button>
      </form>
      <div class="llos-advisor-hints" aria-label="Consultas de ejemplo">
        <button type="button" data-prompt="Busco un ventilador económico">Ventiladores</button>
        <button type="button" data-prompt="Necesito herramientas para casa">Herramientas</button>
        <button type="button" data-prompt="Quiero una bicicleta">Bicicletas</button>
      </div>
      <div class="llos-advisor-answer" id="llos-advisor-answer" aria-live="polite" hidden></div>`;
    hero.insertAdjacentElement("afterend", section);

    const form = section.querySelector("#llos-advisor-form");
    const need = section.querySelector("#llos-need");
    const budget = section.querySelector("#llos-budget");
    const answer = section.querySelector("#llos-advisor-answer");

    function advise(query, maxBudget) {
      const products = (window.PRODUCTS || []).filter(p => p && p.id && p.name && p.affiliateDeclared === true && validAffiliate(p.affiliateUrl));
      const q = normalize(query);
      const aliases = {
        taladro:["taladro","taladros","atornillador"],
        amoladora:["amoladora","amoladoras","galletera"],
        destornillador:["destornillador","destornilladores"],
        llave:["llave","llaves","tubo","tubos"],
        kitHerramientas:["kit","maletin","maletines","juego de herramientas"],
        ventilador:["ventilador","ventilacion","refrescar","aire"],
        herramienta:["herramienta","herramientas"],
        bicicleta:["bicicleta","bicicletas","bici"],
        cortadora:["cortadora","maquina","pelo","barba"],
        reposera:["reposera","silla","camping","plegable"],
        secaplatos:["secaplatos","escurridor","platos","cocina"]
      };
      // Las búsquedas específicas tienen prioridad sobre la categoría general.
      const intentOrder = ["taladro","amoladora","destornillador","llave","kitHerramientas","ventilador","bicicleta","cortadora","reposera","secaplatos","herramienta"];
      let intent = intentOrder.find(key => aliases[key].some(word => q.split(" ").includes(word)));
      const typeForIntent = {
        taladro:["taladro"], amoladora:["amoladora"], destornillador:["destornillador"],
        llave:["llave","tubo"], kitHerramientas:["kit","maletin"],
        ventilador:["ventilador","ventilacion"], herramienta:["herramienta"],
        bicicleta:["bicicleta"], cortadora:["cortadora"], reposera:["reposera"], secaplatos:["secaplatos"]
      };
      let matches = products.filter(p => {
        const name = normalize(p.name);
        const category = normalize(p.category);
        const productType = normalize(p.productType);
        if (intent) {
          const allowed = typeForIntent[intent] || [];
          return allowed.some(term =>
            name.split(" ").includes(term) ||
            category.split(" ").includes(term) ||
            productType.split(" ").includes(term)
          );
        }
        const searchable = normalize([p.name, p.category, p.productType].join(" "));
        const words = q.split(" ").filter(w => w.length > 3 && !["busco","quiero","necesito","economico","economica","barato","barata","para","habitacion"].includes(w));
        return words.length > 0 && words.some(w => searchable.split(" ").includes(w));
      });
      if (Number.isFinite(maxBudget) && maxBudget > 0) {
        matches = matches.filter(p => p.price != null && Number(p.price) <= maxBudget);
      }
      matches.sort((a,b) => {
        if (a.price == null) return 1;
        if (b.price == null) return -1;
        return Number(a.price)-Number(b.price);
      });
      answer.hidden = false;
      if (!matches.length) {
        answer.innerHTML = `<h3>Todavía no tengo una opción adecuada</h3><p>No encontré productos afiliados de nuestro catálogo que coincidan${maxBudget ? " con ese presupuesto" : " con tu búsqueda"}. Prefiero no mostrarte enlaces que no podamos verificar como parte de nuestra selección.</p><p>Podés probar con otra necesidad o consultar más adelante cuando incorporemos nuevos productos.</p>`;
        return;
      }
      const visibleMatches = matches.slice(0,3);
      answer.innerHTML = `
        <h3>Estas son las opciones que encontré</h3>
        <p>Encontré ${matches.length} producto(s) que coinciden con tu búsqueda. Te muestro ${visibleMatches.length}. Están ordenados por precio cargado, no por una evaluación independiente de calidad.</p>
        <div class="llos-advisor-cards">${visibleMatches.map(p=>`
          <article class="llos-advisor-card">
            ${p.image ? `<img src="${escapeHtml(p.image)}" alt="${escapeHtml(p.name)}" loading="lazy" onerror="this.hidden=true">` : ""}
            <strong>${escapeHtml(p.name)}</strong>
            <small>${p.price == null ? "Precio a consultar" : money(Number(p.price))}</small>
            <p>${escapeHtml(p.description || "Consultá los detalles en la publicación.")}</p>
            <a href="${escapeHtml(p.affiliateUrl)}" target="_blank" rel="sponsored nofollow noopener">Ver publicación ↗</a>
          </article>`).join("")}</div>
        <p class="llos-advisor-note">Los precios son los datos cargados en nuestro catálogo y pueden cambiar. Confirmá precio final, stock, envío, cuotas y características en Mercado Libre. Los enlaces de esta selección fueron aportados como enlaces afiliados. Podemos recibir una comisión sin costo adicional para vos.</p>`;
    }

    form.addEventListener("submit", event => {
      event.preventDefault();
      const amount = Number(budget.value);
      advise(need.value.trim(), budget.value.trim() ? amount : null);
    });
    section.querySelectorAll("[data-prompt]").forEach(button => button.addEventListener("click", () => {
      need.value = button.dataset.prompt;
      advise(need.value, budget.value.trim() ? Number(budget.value) : null);
    }));
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount);
  else mount();
})();