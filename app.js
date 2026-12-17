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
    const descriptionText = String(product.description || "").trim();
    const safeDescription = escapeHtml(descriptionText);
    const showDescription = descriptionText && descriptionText.toLocaleLowerCase("es-AR") !== String(product.name || "").trim().toLocaleLowerCase("es-AR");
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
        ${showDescription ? `<p class="product-description">${safeDescription}</p>` : ""}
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
    const host = url.hostname.toLowerCase();
    const allowed = host === "meli.la" || host === "mercadolibre.com.ar" || host.endsWith(".mercadolibre.com.ar");
    return url.protocol === "https:" && allowed ? escapeHtml(url.href) : "#";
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
      .filter(product => {
        if (!product || !product.id || !String(product.name || "").trim()) return false;
        if (existingIds.has(product.id) || safeAffiliateUrl(product.affiliateUrl) === "#") return false;
        if (product.price != null && (!Number.isFinite(Number(product.price)) || Number(product.price) <= 0)) return false;
        return true;
      })
      .map(product => ({
        id: product.id,
        name: String(product.name).trim(),
        category: product.category || "Otros",
        description: product.description || "",
        price: product.price == null ? null : Number(product.price),
        currency: product.currency || "ARS",
        image: safeImageUrl(product.image) || "",
        affiliateUrl: product.affiliateUrl,
        affiliateDeclared: true,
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


// LLOS: recomendaciones basadas únicamente en enlaces afiliados válidos del catálogo.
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
    .llos-reason{font-size:11px;line-height:1.5;color:#52636e;margin:0 0 12px;padding:0 13px}
    .llos-disclaimer{font-size:10px;line-height:1.6;color:#74818a;margin:16px 0 0}
    @media(max-width:760px){.llos-panel{margin:18px;padding:17px}.llos-results{grid-template-columns:1fr}.llos-result .product-visual{height:160px}.llos-panel h2{font-size:19px}}
  `;
  document.head.appendChild(style);
}

// Coincidencias externas: solo se incorporan si el ID exacto ya existe en el catálogo afiliado.
let LLOS_EXTERNAL_MATCHES = [];
let LLOS_EXTERNAL_STATUS = "";
let llosExternalSearchTimer = null;
let llosExternalSearchSequence = 0;

const LLOS_STOPWORDS = new Set([
  "para","con","sin","una","uno","unos","unas","que","del","las","los","por","como",
  "quiero","busco","necesito","mejor","barato","barata","economico","economica",
  "opcion","opciones","comprar","compra","de","el","la","un"
]);
const LLOS_SYNONYMS = {
  "ventilacion":"ventilador","ventiladores":"ventilador","bicicletas":"bicicleta",
  "herramientas":"herramienta","kits":"kit","reposeras":"reposera","sillas":"silla"
};

function llosNormalize(value) {
  return String(value || "").toLocaleLowerCase("es-AR")
    .normalize("NFD").replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]+/g, " ").trim();
}
function llosTokens(value) {
  return llosNormalize(value).split(/\s+/)
    .filter(word => word.length > 2 && !LLOS_STOPWORDS.has(word))
    .map(word => LLOS_SYNONYMS[word] || word);
}
function llosProductText(product) {
  return llosTokens([product.name,product.category,product.description,
    ...(Array.isArray(product.attributes)?product.attributes:[])].join(" "));
}
function llosScore(product,tokens) {
  const name=llosTokens(product.name), category=llosTokens(product.category), description=llosTokens(product.description);
  let score=0, matched=0;
  for(const token of tokens) {
    if(name.includes(token)){score+=6;matched++;}
    else if(category.includes(token)){score+=4;matched++;}
    else if(description.includes(token)){score+=1;matched++;}
  }
  return {score,coverage:tokens.length?matched/tokens.length:0};
}
function llosMainIntent(tokens) {
  const known=["ventilador","bicicleta","herramienta","kit","reposera","silla","cortadora","secaplatos"];
  return tokens.find(token=>known.includes(token))||tokens[0]||"";
}
function llosComparable(a,b) {
  return llosNormalize(a.product.productType||a.product.category||"") ===
    llosNormalize(b.product.productType||b.product.category||"");
}
function renderLlosRecommendations() {
  const panel=document.getElementById("llos-recommendations");
  if(!panel)return;
  const tokens=llosTokens(searchInput.value.trim());
  if(!tokens.length){panel.hidden=true;return;}
  const intent=llosMainIntent(tokens);
  const attributeWords=new Set(["silencioso","silenciosa","dormitorio","habitacion","estudio","consumo","ahorro","potente","inalambrico","inalambrica","liviano","liviana","plegable","resistente"]);
  const requestedAttributes=tokens.filter(token=>attributeWords.has(token));
  const allAffiliateProducts=[...(window.PRODUCTS||[]),...LLOS_EXTERNAL_MATCHES];
  const uniqueAffiliateProducts=[...new Map(allAffiliateProducts.filter(product=>product&&product.id).map(product=>[String(product.id),product])).values()];
  const candidates=uniqueAffiliateProducts
    .filter(product=>product&&product.name&&safeAffiliateUrl(product.affiliateUrl)!=="#")
    .map(product=>({product,...llosScore(product,tokens)}))
    .filter(item=>llosProductText(item.product).includes(intent)&&item.score>0&&item.coverage>=(requestedAttributes.length?0.25:0.5))
    .sort((a,b)=>b.score-a.score||a.product.name.localeCompare(b.product.name,"es-AR"));
  const results=document.getElementById("llos-results");
  const summary=document.getElementById("llos-summary");
  panel.hidden=false;
  if(!candidates.length){
    summary.textContent="No encontramos una opción afiliada con coincidencia suficiente. "+LLOS_EXTERNAL_STATUS;
    results.innerHTML='<p class="empty-state">No hay una coincidencia adecuada en nuestro catálogo afiliado. Preferimos no recomendarte un producto que no responda a tu búsqueda.</p>';
    return;
  }
  const selected=[];
  const add=(item,label,reason)=>{
    if(item&&!selected.some(entry=>entry.product.id===item.product.id)&&selected.length<3)selected.push({...item,label,reason});
  };
  const best=candidates[0];
  add(best,"Coincidencia más relevante","Coincide con tu búsqueda por el nombre, la categoría o la descripción.");
  const comparable=candidates.filter(item=>llosComparable(best,item)&&item.product.price!=null&&Number.isFinite(Number(item.product.price))&&Number(item.product.price)>0);
  const cheapest=[...comparable].sort((a,b)=>Number(a.product.price)-Number(b.product.price))[0];
  if(cheapest&&cheapest.product.id!==best.product.id)add(cheapest,"Menor precio cargado · comparable","Es el precio cargado más bajo entre productos del mismo tipo. Confirmá el precio vigente en la tienda.");
  add(candidates.find(item=>!selected.some(entry=>entry.product.id===item.product.id)),"Otra opción relacionada","También presenta coincidencias con tu búsqueda. Compará sus detalles antes de decidir.");
  const missing=requestedAttributes.filter(attribute=>!candidates.some(item=>llosProductText(item.product).includes(attribute)));
  summary.textContent="LLOS encontró "+candidates.length+" producto(s) afiliado(s) relacionados en nuestro catálogo. "+LLOS_EXTERNAL_STATUS;
  results.innerHTML=selected.map(item=>`
    <article class="llos-result"><span class="llos-result-label">${escapeHtml(item.label)}</span>
      ${productCards([item.product])}<p class="llos-reason">${escapeHtml(item.reason)}</p>
    </article>`).join("");
  if(missing.length)results.insertAdjacentHTML("beforeend",
    '<p class="llos-reason" style="grid-column:1/-1">No tenemos datos suficientes para verificar estas características solicitadas: '+
    escapeHtml(missing.join(", "))+'. Revisá la descripción del vendedor antes de comprar.</p>');
}
installLlosSearchPanel();


async function llosSearchMercadoLibre(query) {
  const sequence = ++llosExternalSearchSequence;
  const normalizedQuery = String(query || "").trim();
  if (normalizedQuery.length < 2) {
    LLOS_EXTERNAL_MATCHES = [];
    LLOS_EXTERNAL_STATUS = "";
    renderLlosRecommendations();
    return;
  }

  LLOS_EXTERNAL_STATUS = "Consultando publicaciones de Mercado Libre…";
  renderLlosRecommendations();

  try {
    const endpoint = "https://compra-inteligente-catalog-api-z24f.onrender.com/api/catalog/search?q="
      + encodeURIComponent(normalizedQuery) + "&limit=50";
    const response = await fetch(endpoint, {
      headers: { "Accept": "application/json" }
    });
    if (!response.ok) throw new Error("La búsqueda externa no está disponible.");
    const payload = await response.json();
    if (sequence !== llosExternalSearchSequence) return;

    const affiliateById = new Map(
      (window.PRODUCTS || [])
        .filter(product => product && (product.mercadoLibreItemId || product.id) && product.name && safeAffiliateUrl(product.affiliateUrl) !== "#")
        .map(product => [String(product.mercadoLibreItemId || product.id), product])
    );

    LLOS_EXTERNAL_MATCHES = (payload.results || []).flatMap(result => {
      const affiliateProduct = affiliateById.get(String(result.id || ""));
      if (!affiliateProduct) return [];
      const livePrice = Number(result.price);
      return [{
        ...affiliateProduct,
        price: Number.isFinite(livePrice) && livePrice > 0 ? livePrice : affiliateProduct.price,
        currency: result.currency_id || affiliateProduct.currency || "ARS"
      }];
    });
    LLOS_EXTERNAL_STATUS = "Mercado Libre consultado: "+LLOS_EXTERNAL_MATCHES.length+" coincidencia(s) exacta(s) con enlaces afiliados de nuestro catálogo.";
    renderLlosRecommendations();
  } catch {
    // Si Mercado Libre o la conexión no responden, se conserva el catálogo afiliado local.
    if (sequence === llosExternalSearchSequence) {
      LLOS_EXTERNAL_MATCHES = [];
      LLOS_EXTERNAL_STATUS = "No pudimos conectar con la búsqueda externa; mostramos solo el catálogo afiliado.";
      renderLlosRecommendations();
    }
  }
}

searchInput.addEventListener("input", () => {
  clearTimeout(llosExternalSearchTimer);
  llosExternalSearchTimer = setTimeout(() => llosSearchMercadoLibre(searchInput.value), 450);
});
