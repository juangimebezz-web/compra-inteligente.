(() => {
  const API_BASE = "https://compra-inteligente-catalog-api-z24f.onrender.com";
  const loginForm = document.getElementById("login-form");
  const importForm = document.getElementById("import-form");
  const loginSection = document.getElementById("login-section");
  const importSection = document.getElementById("import-section");
  const loginButton = document.getElementById("login-button");
  const importButton = document.getElementById("submit");
  const status = document.getElementById("status");
  const passwordInput = document.getElementById("password");

  async function request(path, options = {}) {
    return fetch(API_BASE + path, {
      credentials: "include",
      ...options
    });
  }

  function showSession(active) {
    loginSection.hidden = active;
    importSection.hidden = !active;
    if (active) {
      passwordInput.value = "";
      status.textContent = "Sesión activa. No tendrás que volver a ingresar tu contraseña durante 30 días en este navegador.";
    } else {
      status.textContent = "Ingresá con tus credenciales administrativas para continuar.";
    }
  }

  async function checkSession() {
    try {
      const response = await request("/api/admin/session");
      const result = await response.json();
      showSession(response.ok && result.authenticated === true);
    } catch (_) {
      status.textContent = "No se pudo conectar con el servicio. Revisá tu conexión e intentá nuevamente.";
    }
  }

  loginForm.addEventListener("submit", async event => {
    event.preventDefault();
    loginButton.disabled = true;
    status.textContent = "Verificando acceso…";
    try {
      const response = await request("/api/admin/session/login", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          username: document.getElementById("username").value.trim(),
          password: passwordInput.value
        })
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        status.textContent = result.error || "No se pudo iniciar sesión.";
        return;
      }
      loginForm.reset();
      showSession(true);
    } catch (_) {
      status.textContent = "No se pudo conectar con el servicio. Intentá nuevamente.";
    } finally {
      passwordInput.value = "";
      loginButton.disabled = false;
    }
  });

  document.getElementById("logout").addEventListener("click", async () => {
    try {
      await request("/api/admin/session/logout", {method: "POST"});
    } finally {
      showSession(false);
    }
  });

  importForm.addEventListener("submit", async event => {
    event.preventDefault();
    const file = document.getElementById("file").files[0];
    if (!file) {
      status.textContent = "Seleccioná un archivo CSV.";
      return;
    }
    if (!file.name.toLowerCase().endsWith(".csv")) {
      status.textContent = "El archivo debe tener extensión .csv.";
      return;
    }

    importButton.disabled = true;
    status.textContent = "Importando…";
    try {
      const body = new FormData();
      body.append("file", file);
      const response = await request("/api/admin/catalog/import", {
        method: "POST",
        body
      });
      const result = await response.json().catch(() => ({}));
      if (response.status === 401) {
        showSession(false);
        status.textContent = "La sesión venció. Ingresá nuevamente para continuar.";
      } else if (!response.ok) {
        status.textContent = result.error || "No se pudo importar el archivo. Revisá los datos e intentá nuevamente.";
      } else {
        status.textContent = "Importación completada. Productos importados o actualizados: " + result.imported + ".";
        importForm.reset();
      }
    } catch (_) {
      status.textContent = "No se pudo conectar con el catálogo. Intentá nuevamente cuando el servicio esté disponible.";
    } finally {
      importButton.disabled = false;
    }
  });

  checkSession();
})();
