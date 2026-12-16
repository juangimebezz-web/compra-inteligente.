const grid = document.getElementById("product-grid");
const searchInput = document.getElementById("search-input");
const categoryList = document.getElementById("category-list");
const resultCount = document.getElementById("result-count");
const emptyState = document.getElementById("empty-state");
const sortSelect = document.getElementById("sort-select");
let activeCategory = "Todos";

function formatPrice(product) {
  return new Intl.NumberFormat("es-AR", {
    style: "currency",
    currency: product.currency || "ARS",
    maximumFractionDigits: 0
  }).format(product.price);
}

function productCards(products) {
  return products.map(product => {
    const safeName = escapeHtml(product.name);
    const safeDescription = escapeHtml(product.description);
    const safeCategory = escapeHtml(product.category);
    const safeUrl = safeAffiliateUrl(product.affiliateUrl);
    const safeImage = safeImageUrl(product.image);
    return `<article class="product-card">
      <div class="product-visual">
        <span class="product-category">${safeCategory}</span>
        <span class="product-symbol" aria-hidden="true">${escapeHtml(product.symbol || "🛍️")}</span>
        ${safeImage ? `<img class="product-photo" src="${safeImage}" alt="${safeName}" loading="lazy" onerror="this.hidden=true">` : ""}
      </div>
      <div class="product-info">
        <h3>${safeName}</h3>
        <p class="product-description">${safeDescription}</p>
        <p class="product-price">${product.price == null ? "Consultar precio" : formatPrice(product)}</p>
        <a class="buy-button" href="${safeUrl}" target="_blank" rel="sponsored nofollow noopener">Ver en la tienda <span aria-hidden="true">↗</span></a>
      </div>
    </article>`;
  }).join("");
}

function renderCategoryFilters() {
  const categories = [...new Set((window.PRODUCTS || [])
    .map(product => String(product.category || "").trim())
    .filter(Boolean))]
    .sort((a, b) => a.localeCompare(b, "es-AR"));
  const buttons = ["Todos", ...categories].map(category => {
    const active = category === activeCategory;
    return `<button class="category-chip${active ? " active" : ""}" data-category="${escapeHtml(category)}" type="button" aria-pressed="${active}">${escapeHtml(category)}</button>`;
  });
  categoryList.innerHTML = buttons.join("");
}

function renderProducts() {
  const term = searchInput.value.trim().toLocaleLowerCase("es-AR");
  const allProducts = window.PRODUCTS || [];
  const featuredGrid = document.getElementById("featured-grid");
  if (featuredGrid) {
    featuredGrid.innerHTML = productCards(allProducts.filter(product => product.featured));
  }
  let products = allProducts.filter(product => {
    const matchesCategory = activeCategory === "Todos" || product.category === activeCategory;
    const searchable = [product.name, product.description, product.category].join(" ").toLocaleLowerCase("es-AR");
    return matchesCategory && searchable.includes(term);
  });

  if (sortSelect?.value === "price-asc") {
    products = [...products].sort((a, b) => (a.price == null ? Infinity : Number(a.price)) - (b.price == null ? Infinity : Number(b.price)));
  } else if (sortSelect?.value === "price-desc") {
    products = [...products].sort((a, b) => {
      const priceA = a.price == null ? -Infinity : Number(a.price);
      const priceB = b.price == null ? -Infinity : Number(b.price);
      return priceB - priceA;
    });
  }

  resultCount.textContent = products.length === 1 ? "1 producto" : products.length + " productos";
  emptyState.hidden = products.length !== 0;
  grid.innerHTML = productCards(products);
  renderLlosRecommendations();
}
function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

function safeImageUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" ? escapeHtml(url.href) : "";
  } catch {
    return "";
  }
}

function safeAffiliateUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" ? escapeHtml(url.href) : "#";
  } catch {
    return "#";
  }
}

renderCategoryFilters();
searchInput.addEventListener("input", renderProducts);
sortSelect?.addEventListener("change", renderProducts);
categoryList.addEventListener("click", event => {
  const button = event.target.closest("button[data-category]");
  if (!button) return;
  activeCategory = button.dataset.category;
  categoryList.querySelectorAll("button").forEach(item => {
    const selected = item === button;
    item.classList.toggle("active", selected);
    item.setAttribute("aria-pressed", String(selected));
  });
  renderProducts();
});

document.getElementById("current-year").textContent = new Date().getFullYear();
renderProducts();

async function loadImportedProducts() {
  try {
    const response = await fetch("https://compra-inteligente-catalog-api-z24f.onrender.com/api/catalog/products", {
      headers: { "Accept": "application/json" }
    });
    if (!response.ok) return;
    const payload = await response.json();
    const existingIds = new Set((window.PRODUCTS || []).map(product => product.id));
    const imported = (payload.products || [])
      .filter(product => product && product.id && product.name && product.affiliateUrl && !existingIds.has(product.id))
      .map(product => ({
        id: product.id,
        name: product.name,
        category: product.category,
        description: product.description || "",
        price: product.price == null ? null : Number(product.price),
        currency: product.currency || "ARS",
        image: product.image || "",
        affiliateUrl: product.affiliateUrl,
        featured: Boolean(product.featured),
        symbol: "🛍️"
      }));
    window.PRODUCTS = [...(window.PRODUCTS || []), ...imported];
    renderCategoryFilters();
    renderProducts();
  } catch {
    // El catálogo local sigue disponible aunque la API de productos adicionales no responda.
  }
}

loadImportedProducts();


// LLOS: recomendaciones basadas exclusivamente en el catálogo de enlaces afiliados.
function installLlosSearchPanel() {
  if (document.getElementById("llos-recommendations")) return;
  const hero = document.querySelector(".hero-banner");
  if (!hero) return;
  hero.insertAdjacentHTML("afterend", `
    <section class="llos-panel" id="llos-recommendations" aria-live="polite" hidden>
      <div class="llos-panel-heading">
        <span class="llos-orb">✦</span>
        <div><p class="llos-kicker">ASISTENTE DE COMPRAS</p><h2>LLOS seleccionó estas opciones</h2>
        <p class="llos-subtitle" id="llos-summary">Comparando productos afiliados de nuestro catálogo.</p></div>
      </div>
      <div class="llos-results" id="llos-results"></div>
      <p class="llos-disclaimer">La selección se realiza entre productos afiliados cargados en Comprá Inteligente. Los precios son orientativos y pueden cambiar. Confirmá precio, envío, cuotas, stock y reputación del vendedor en la tienda antes de comprar.</p>
    </section>`);
  const style = document.createElement("style");
  style.textContent = `
    .llos-panel{max-width:1072px;margin:26px auto 8px;padding:25px;background:#fff;border:1px solid #dce8f8;border-radius:16px;box-shadow:0 8px 28px #2632380b}
    .llos-panel-heading{display:flex;gap:13px;align-items:flex-start;margin-bottom:18px}
    .llos-orb{width:40px;height:40px;flex:none;border-radius:13px;background:#eaf2ff;color:#3483fa;display:grid;place-items:center;font-size:23px}
    .llos-kicker{font-size:10px;letter-spacing:1.5px;font-weight:850;color:#3483fa;margin:0 0 5px}
    .llos-panel h2{font-size:22px;margin:0;color:#263238}
    .llos-subtitle{font-size:12px;color:#687782;margin:6px 0 0}
    .llos-results{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
    .llos-result{border:1px solid #e5e8eb;border-radius:12px;overflow:hidden;min-width:0}
    .llos-result-label{display:block;padding:9px 12px;background:#f2f7ff;color:#2468c7;font-size:10px;font-weight:850}
    .llos-result .product-card{border:0;border-radius:0;box-shadow:none}
    .llos-result .product-visual{height:145px}
    .llos-result .product-info{padding:13px}
    .llos-result .product-description{min-height:0}
    .llos-reason{font-size:11px;line-height:1.5;color:#52636e;margin:0 0 12px}
    .llos-disclaimer{font-size:10px;line-height:1.6;color:#74818a;margin:16px 0 0}
    @media(max-width:760px){.llos-panel{margin:18px;padding:17px}.llos-results{grid-template-columns:1fr}.llos-result .product-visual{height:160px}.llos-panel h2{font-size:19px}}
  `;
  document.head.appendChild(style);
}

function llosTokens(value) {
  return String(value || "").toLocaleLowerCase("es-AR")
    .normalize("NFD").replace(/[\\u0300-\\u036f]/g, "")
    .split(/[^a-z0-9]+/).filter(word => word.length > 2);
}

function llosScore(product, queryTokens, fullQuery) {
  const name = llosTokens(product.name);
  const category = llosTokens(product.category);
  const description = llosTokens(product.description);
  let score = 0;
  for (const token of queryTokens) {
    if (name.includes(token)) score += 5;
    else if (category.includes(token)) score += 3;
    else if (description.includes(token)) score += 1;
  }
  const normalizedName = String(product.name || "").toLocaleLowerCase("es-AR").normalize("NFD").replace(/[\\u0300-\\u036f]/g, "");
  if (fullQuery.length >= 4 && normalizedName.includes(fullQuery)) score += 4;
  if (product.price != null && Number(product.price) > 0) score += 0.25;
  return score;
}

function renderLlosRecommendations() {
  const panel = document.getElementById("llos-recommendations");
  if (!panel) return;
  const query = searchInput.value.trim();
  const tokens = llosTokens(query);
  if (!tokens.length) {
    panel.hidden = true;
    return;
  }
  const normalizedQuery = query.toLocaleLowerCase("es-AR").normalize("NFD").replace(/[\\u0300-\\u036f]/g, "");
  const candidates = (window.PRODUCTS || [])
    .filter(product => product && product.affiliateUrl && product.name)
    .map(product => ({ product, score: llosScore(product, tokens, normalizedQuery) }))
    .filter(item => item.score >= Math.max(2, tokens.length))
    .sort((a, b) => b.score - a.score);
  const results = document.getElementById("llos-results");
  const summary = document.getElementById("llos-summary");
  panel.hidden = false;
  if (!candidates.length) {
    summary.textContent = "Todavía no tenemos una opción afiliada suficientemente relacionada con esa búsqueda.";
    results.innerHTML = '<p class="empty-state">No encontramos una coincidencia adecuada en nuestro catálogo afiliado. No te mostraremos publicaciones sin enlace afiliado verificado.</p>';
    return;
  }

  const selected = [];
  const add = (item, label, reason) => {
    if (item && !selected.some(entry => entry.product.id === item.product.id) && selected.length < 3) {
      selected.push({ ...item, label, reason });
    }
  };
  add(candidates[0], "Mejor coincidencia", "Es la opción que más términos de tu búsqueda coincide con el nombre, la categoría y la descripción.");
  const priced = candidates.filter(item => item.product.price != null && Number(item.product.price) > 0)
    .sort((a, b) => Number(a.product.price) - Number(b.product.price));
  add(priced.find(item => !selected.some(entry => entry.product.id === item.product.id)), "Alternativa de menor precio", "Es la alternativa con precio cargado más bajo entre las coincidencias. Verificá el precio final en la tienda.");
  add(candidates.find(item => !selected.some(entry => entry.product.id === item.product.id)), "Otra opción relacionada", "También coincide con tu búsqueda y amplía las alternativas disponibles.");

  summary.textContent = "LLOS comparó " + candidates.length + " producto(s) afiliado(s) relacionados de nuestro catálogo.";
  results.innerHTML = selected.map(item => `
    <article class="llos-result">
      <span class="llos-result-label">${escapeHtml(item.label)}</span>
      ${productCards([item.product])}
      <p class="llos-reason">${escapeHtml(item.reason)}</p>
    </article>`).join("");
}

installLlosSearchPanel();
