(() => {
"use strict";
const API = "https://compra-inteligente-catalog-api-z24f.onrender.com";
const $ = id => document.getElementById(id);
const state = { candidates: [] };
const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
async function api(path, options={}) {
  const headers = {...(options.headers || {})};
  if (options.body !== undefined && !(options.body instanceof FormData)) headers["Content-Type"] = "application/json";
  const response = await fetch(API + path, {...options, credentials:"include", cache:"no-store", headers});
  let data = {};
  try { data = await response.json(); } catch (_) {}
  if (!response.ok) {
    const error = new Error(data.error || "No se pudo completar la operación.");
    error.status = response.status;
    throw error;
  }
  return data;
}
function status(id, message, error=false) { const el=$(id); el.textContent=message; el.style.color=error?"#b42318":"#167344"; }
function showApp() { $("login").classList.add("hidden"); $("app").classList.remove("hidden"); load(); }
async function checkSession() {
  status("loginStatus","Comprobando la sesión protegida...");
  try {
    const data = await api("/api/admin/session");
    if (data.authenticated === true) {
      showApp();
    } else {
      $("app").classList.add("hidden");
      $("login").classList.remove("hidden");
      status("loginStatus","La API no recibió una sesión activa. Si el importador sí la reconoce, esta comprobación nos permite detectar la diferencia.",true);
    }
  } catch (error) {
    $("app").classList.add("hidden");
    $("login").classList.remove("hidden");
    status("loginStatus","No se pudo comprobar la sesión (HTTP "+(error.status || "sin respuesta")+"). Revisá la conexión.",true);
  }
}
$("loginBtn").addEventListener("click", async () => {
  status("loginStatus","Ingresando...");
  try {
    await api("/api/admin/session/login",{method:"POST",body:JSON.stringify({username:$("username").value,password:$("password").value})});
    $("password").value="";
    showApp();
  } catch(e) { status("loginStatus",e.message,true); }
});
$("logoutBtn").addEventListener("click",async()=>{
  try { await api("/api/admin/session/logout",{method:"POST",body:"{}"}); }
  catch(_) {}
  $("app").classList.add("hidden");$("login").classList.remove("hidden");
  status("loginStatus","Sesión cerrada.");
});
$("importLinkBtn").addEventListener("click",async()=>{
 const url=$("productLink").value.trim();
 if(!url){status("linkStatus","Pegá primero el enlace del producto.",true);return;}
 const button=$("importLinkBtn");
 button.disabled=true;button.textContent="Consultando Mercado Libre...";
 status("linkStatus","Recuperando los datos de la publicación...");
 try{
  const data=await api("/api/admin/candidates/import-link",{method:"POST",body:JSON.stringify({url})});
  const product=data.candidate||{};
  const price=product.price!==null&&product.price!==undefined?" · $"+product.price+" "+(product.currency||"ARS"):" · precio no disponible";
  status("linkStatus","Producto agregado: "+(product.name||"Producto")+" · "+(product.category||"Sin categoría")+price+". Revisá la ficha abajo.");
  $("productLink").value="";
  await load();
 }catch(e){status("linkStatus",e.message,true);}
 finally{button.disabled=false;button.textContent="Detectar y agregar producto";}
});
$("bulkBtn").addEventListener("click",async()=>{
 status("bulkStatus","Revisando lote...");
 try { const items=JSON.parse($("bulk").value); if(!Array.isArray(items)) throw new Error("El contenido debe ser una lista JSON."); const data=await api("/api/admin/candidates",{method:"POST",body:JSON.stringify({candidates:items})}); status("bulkStatus",data.message+" ("+data.saved+")"); $("bulk").value=""; await load(); }
 catch(e){status("bulkStatus",e.message,true);}
});
$("refreshBtn").addEventListener("click",load);
async function load(){
 status("globalStatus","Actualizando...");
 try {
  const data=await api("/api/admin/candidates"); state.candidates=data.candidates||[];
  const pending=state.candidates.filter(x=>x.status!=="published").length;
  $("count").textContent=state.candidates.length;$("pending").textContent=pending;$("published").textContent=state.candidates.length-pending;
  render();status("globalStatus","Lista actualizada.");
 } catch(e) {
  if (e.status === 401) {
    try {
      const sessionData = await api("/api/admin/session");
      status("globalStatus",sessionData.authenticated === true
        ? "La sesión está activa en la API, pero el endpoint de candidatos respondió 401. Detectamos una diferencia interna de autorización."
        : "La API informa que no hay una sesión activa. Volvé al importador para comprobar el acceso.",true);
    } catch(_) { status("globalStatus","No se pudo verificar la sesión después del rechazo (HTTP 401).",true); }
  } else status("globalStatus",e.message,true);
  $("items").innerHTML='<p class="muted">No se pudieron cargar los candidatos.</p>';
 }
}
function render(){
 if(!state.candidates.length){$("items").innerHTML='<p class="muted">Todavía no hay candidatos guardados.</p>';return;}
 $("items").innerHTML=state.candidates.map(item=>{
  const image=item.image?'<img src="'+escapeHtml(item.image)+'" alt="">':'<div style="width:76px;height:76px;background:#f1f4f8;border-radius:8px;display:grid;place-items:center;color:#8a99aa">Foto</div>';
  const published=item.status==="published";
  return '<article class="item">'+image+'<div><h3>'+escapeHtml(item.name)+'</h3><p>'+escapeHtml(item.category)+' · ID '+escapeHtml(item.id)+(item.price!==null?' · $'+escapeHtml(item.price):'')+'</p><p>'+escapeHtml(item.description||"Sin descripción")+'</p><span class="tag '+(published?'ok':'')+'">'+(published?'Publicado':'Pendiente de enlace afiliado')+'</span>'+
   (published?'<p>Enlace afiliado guardado.</p>':'<div class="row"><input id="category-'+escapeHtml(item.id)+'" value="'+escapeHtml(item.category==='Sin categoría'?'':item.category)+'" placeholder="Categoría (ej. Herramientas)"><input id="price-'+escapeHtml(item.id)+'" inputmode="decimal" value="'+(item.price!==null?escapeHtml(item.price):'')+'" placeholder="Precio en pesos (ej. 8879)"><button class="btn secondary" data-save="'+escapeHtml(item.id)+'">Guardar datos</button></div><div class="row"><input id="aff-'+escapeHtml(item.id)+'" placeholder="Pegá el enlace afiliado HTTPS"><button class="btn" data-publish="'+escapeHtml(item.id)+'">Verificar y publicar</button><button class="btn danger" data-delete="'+escapeHtml(item.id)+'">Eliminar</button></div>')+
  '</div></article>';
 }).join("");
 document.querySelectorAll("[data-save]").forEach(btn=>btn.addEventListener("click",()=>saveDetails(btn.dataset.save)));
 document.querySelectorAll("[data-publish]").forEach(btn=>btn.addEventListener("click",()=>publish(btn.dataset.publish)));
 document.querySelectorAll("[data-delete]").forEach(btn=>btn.addEventListener("click",()=>remove(btn.dataset.delete)));
}
async function saveDetails(id){
 const category=$("category-"+id)?.value.trim();
 const price=$("price-"+id)?.value.trim() || null;
 if(!category){status("globalStatus","Completá la categoría antes de guardar.",true);return;}
 try{
  const data=await api("/api/admin/candidates/"+encodeURIComponent(id),{method:"PATCH",body:JSON.stringify({category,price})});
  status("globalStatus",data.message);await load();
 }catch(e){status("globalStatus",e.message,true);}
}
async function publish(id){
 const field=$("aff-"+id); if(!field || !field.value.trim()){status("globalStatus","Pegá primero el enlace afiliado.",true);return;}
 if(!confirm("¿Confirmás que este enlace fue generado desde tu cuenta de Afiliados y Creadores y corresponde a este producto?")) return;
 try{const data=await api("/api/admin/candidates/"+encodeURIComponent(id)+"/publish",{method:"POST",body:JSON.stringify({affiliate_url:field.value.trim()})});status("globalStatus",data.message);await load();}
 catch(e){status("globalStatus",e.message,true);}
}
async function remove(id){
 if(!confirm("¿Eliminar este candidato pendiente?"))return;
 try{await api("/api/admin/candidates/"+encodeURIComponent(id),{method:"DELETE"});status("globalStatus","Candidato eliminado.");await load();}
 catch(e){status("globalStatus",e.message,true);}
}
checkSession();
})();