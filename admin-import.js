(() => {
  const API_BASE = "https://compra-inteligente-catalog-api-z24f.onrender.com";
  const form = document.getElementById("import-form");
  const button = document.getElementById("submit");
  const status = document.getElementById("status");

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const username = document.getElementById("username").value.trim();
    const passwordInput = document.getElementById("password");
    const password = passwordInput.value;
    const file = document.getElementById("file").files[0];

    if (!file) {
      status.textContent = "Seleccioná un archivo CSV.";
      return;
    }
    if (!file.name.toLowerCase().endsWith(".csv")) {
      status.textContent = "El archivo debe tener extensión .csv.";
      return;
    }

    button.disabled = true;
    status.textContent = "Importando…";
    try {
      const body = new FormData();
      body.append("file", file);
      const response = await fetch(API_BASE + "/api/admin/catalog/import", {
        method: "POST",
        headers: {
          "Authorization": "Basic " + btoa(username + ":" + password)
        },
        body
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        status.textContent = result.error || "No se pudo importar el archivo. Revisá los datos e intentá nuevamente.";
      } else {
        status.textContent = "Importación completada. Productos importados o actualizados: " + result.imported + ".";
        form.reset();
      }
    } catch (error) {
      status.textContent = "No se pudo conectar con el catálogo. Intentá nuevamente cuando el servicio esté disponible.";
    } finally {
      passwordInput.value = "";
      button.disabled = false;
    }
  });
})();
