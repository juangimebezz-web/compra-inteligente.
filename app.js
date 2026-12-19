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
    const recommendation = product.featured
      ? '<span class="product-badge">Selección Conexia</span>'
      : "";
    return `<article class="product-card">
      <div class="product-visual">
        <span class="product-category">${safeCategory}</span>
        ${recommendation}
        <span class="product-symbol" aria-hidden="true">${escapeHtml(product.symbol || "🛍️")}</span>
        ${safeImage ? `<img class="product-photo" src="${safeImage}" alt="${safeName}" loading="lazy" onerror="this.hidden=true">` : ""}
      </div>
      <div class="product-info">
        <h3>${safeName}</h3>
        <p class="product-description">${safeDescription}</p>
        <p class="product-price">${product.price == null ? "Consultar precio en Mercado Libre" : `Precio de referencia: ${formatPrice(product)}`}</p>
        <a class="buy-button" href="${safeUrl}" target="_blank" rel="sponsored nofollow noopener">Ver producto en Mercado Libre <span aria-hidden="true">↗</span></a>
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
