const grid = document.getElementById("product-grid");
const searchInput = document.getElementById("search-input");
const categoryList = document.getElementById("category-list");
const resultCount = document.getElementById("result-count");
const emptyState = document.getElementById("empty-state");
const marketplaceSection = document.getElementById("marketplace-results");
const marketplaceGrid = document.getElementById("marketplace-grid");
const marketplaceStatus = document.getElementById("marketplace-status");
const marketplaceMore = document.getElementById("marketplace-more");
const MARKETPLACE_API = "https://compra-inteligente-catalog-api-z24f.onrender.com/api/catalog/search";
const MARKETPLACE_LIMIT = 30;
let activeCategory = "Todos";
let marketplaceOffset = 0;
let marketplaceTotal = 0;
let marketplaceQuery = "";
let marketplaceTimer = null;
let marketplaceController = null;
let marketplaceItems = [];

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

function marketplaceCards(items) {
  return items.map(item => {
    const name = escapeHtml(item.title || "Producto de Mercado Libre");
    const image = safeImageUrl(item.thumbnail);
    const url = safeMarketplaceUrl(item.permalink);
    const price = item.price != null && Number.isFinite(Number(item.price))
      ? formatPrice({ price: Number(item.price), currency: item.currency_id || "ARS" })
      : "Consultar precio";
    return `<article class="product-card marketplace-card">
      <div class="product-visual">
        <span class="product-category">Mercado Libre · No afiliado</span>
        <span class="product-symbol" aria-hidden="true">🛍️</span>
        ${image ? `<img class="product-photo" src="${image}" alt="${name}" loading="lazy" onerror="this.hidden=true">` : ""}
      </div>
      <div class="product-info">
        <h3>${name}</h3>
        <p class="product-description">Publicación encontrada en Mercado Libre. Confirmá precio, vendedor y disponibilidad en la publicación.</p>
        <p class="product-price">${price}</p>
        <a class="buy-button" href="${url}" target="_blank" rel="nofollow noopener">Ver publicación <span aria-hidden="true">↗</span></a>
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
  const products = allProducts.filter(product => {
    const matchesCategory = activeCategory === "Todos" || product.category === activeCategory;
    const searchable = [product.name, product.description, product.category].join(" ").toLocaleLowerCase("es-AR");
    return matchesCategory && searchable.includes(term);
  });

  resultCount.textContent = products.length === 1 ? "1 producto destacado" : products.length + " productos destacados";
  emptyState.hidden = products.length !== 0 || term.length >= 2;
  grid.innerHTML = productCards(products);
}

function scheduleMarketplaceSearch() {
  clearTimeout(marketplaceTimer);
  const query = searchInput.value.trim();
  if (query.length < 2) {
    if (marketplaceController) marketplaceController.abort();
    marketplaceQuery = "";
    marketplaceItems = [];
    marketplaceOffset = 0;
    marketplaceTotal = 0;
    marketplaceSection.hidden = true;
    marketplaceGrid.innerHTML = "";
    marketplaceStatus.textContent = "";
    marketplaceMore.hidden = true;
    renderProducts();
    return;
  }

  marketplaceSection.hidden = false;
  if (query !== marketplaceQuery) {
    marketplaceMore.hidden = true;
    marketplaceGrid.innerHTML = "";
  }
  marketplaceStatus.textContent = "Buscando más publicaciones en Mercado Libre…";
  marketplaceTimer = setTimeout(() => searchMarketplace(query, false), 350);
}

async function searchMarketplace(query, append) {
  if (marketplaceController) marketplaceController.abort();
  marketplaceController = new AbortController();
  if (!append) {
    marketplaceQuery = query;
    marketplaceOffset = 0;
    marketplaceItems = [];
    marketplaceTotal = 0;
    marketplaceGrid.innerHTML = "";
  }

  marketplaceStatus.textContent = append
    ? "Cargando más publicaciones…"
    : "Consultando publicaciones públicas de Mercado Libre…";
  marketplaceMore.disabled = true;

  try {
    const params = new URLSearchParams({
      q: query,
      limit: String(MARKETPLACE_LIMIT),
      offset: String(marketplaceOffset)
    });
    const response = await fetch(`${MARKETPLACE_API}?${params.toString()}`, {
      signal: marketplaceController.signal,
      headers: { "Accept": "application/json" }
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "No se pudo completar la búsqueda.");
    if (query !== searchInput.value.trim()) return;

    marketplaceItems = append
      ? marketplaceItems.concat(data.results || [])
      : (data.results || []);
    marketplaceTotal = Number(data.paging?.total || 0);
    marketplaceOffset = Number(data.paging?.offset || marketplaceOffset) + (data.results || []).length;
    marketplaceGrid.innerHTML = marketplaceCards(marketplaceItems);

    const shown = marketplaceItems.length;
    marketplaceStatus.textContent = marketplaceTotal
      ? `Encontramos ${marketplaceTotal.toLocaleString("es-AR")} publicaciones. Mostrando ${shown}.`
      : "No encontramos publicaciones para esa búsqueda.";
    marketplaceMore.hidden = shown === 0 || shown >= marketplaceTotal || marketplaceOffset > 1000;
    marketplaceMore.disabled = false;
  } catch (error) {
    if (error.name === "AbortError") return;
    marketplaceStatus.textContent = "No pudimos consultar Mercado Libre ahora. Probá nuevamente en unos segundos.";
    marketplaceMore.hidden = true;
    marketplaceMore.disabled = false;
  }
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

function safeMarketplaceUrl(value) {
  try {
    const url = new URL(value);
    const allowed = url.protocol === "https:" &&
      (url.hostname === "mercadolibre.com.ar" ||
       url.hostname.endsWith(".mercadolibre.com.ar") ||
       url.hostname === "mercadolibre.com" ||
       url.hostname.endsWith(".mercadolibre.com"));
    return allowed ? escapeHtml(url.href) : "#";
  } catch {
    return "#";
  }
}

renderCategoryFilters();
searchInput.addEventListener("input", () => {
  renderProducts();
  scheduleMarketplaceSearch();
});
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
marketplaceMore.addEventListener("click", () => {
  if (marketplaceQuery && marketplaceOffset <= 1000) {
    searchMarketplace(marketplaceQuery, true);
  }
});

document.getElementById("current-year").textContent = new Date().getFullYear();
renderProducts();
