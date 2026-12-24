# Comprá Inteligente — API de catálogo

Servicio independiente para el catálogo propio de Comprá Inteligente y, cuando exista autorización, consultas autenticadas a Mercado Libre Argentina (sitio MLA).

## Endpoints

- `GET /health`: estado del servicio.
- `GET /api/catalog/products`: lista los productos adicionales cargados en la base de datos. No requiere OAuth de Mercado Libre.
- `POST /api/admin/catalog/import`: importa o actualiza productos mediante un archivo CSV. Requiere una sesión administrativa o autenticación Basic de respaldo.
- `POST /api/admin/session/login`, `GET /api/admin/session`, `POST /api/admin/session/logout`: acceso administrativo con cookie segura.
- `GET /api/catalog/search?q=ventilador&limit=30&offset=0`: búsqueda autenticada de publicaciones de Mercado Libre. Requiere una cuenta autorizada y tokens OAuth válidos.
- Parámetro opcional `category` para la búsqueda de Mercado Libre: ID de categoría.

## Importación CSV

La página administrativa está disponible en `/admin-import.html` en el sitio público. El archivo debe ser UTF-8 y usar estas columnas:

`id,name,category,description,price,currency,image,affiliate_url,featured`

Obligatorias: `id`, `name`, `category`, `affiliate_url`. Las demás son opcionales. Los enlaces afiliados deben usar HTTPS y un dominio oficial de Mercado Libre o `meli.la`. Las imágenes, si se indican, deben usar HTTPS.

Límites: 5 MB y 1.000 productos por archivo. El identificador `id` permite actualizar un producto en futuras importaciones. Los datos se guardan en la tabla `catalog_products`, separada de los productos iniciales.

## Seguridad y protección de datos

- La importación exige las variables `OAUTH_ADMIN_USERNAME` y `OAUTH_ADMIN_PASSWORD` ya configuradas en Render.
- El panel permite iniciar sesión una vez y mantiene una cookie firmada por Flask, HttpOnly, Secure y SameSite=Lax durante 30 días. La contraseña no se guarda en el navegador.
- Los endpoints de sesión y la importación validan el origen del sitio autorizado. CORS permite credenciales únicamente desde el origen configurado.
- CORS está limitado al sitio público de Comprá Inteligente.
- Los productos cargados por CSV son enlaces afiliados declarados por el administrador; no se convierten automáticamente publicaciones públicas de Mercado Libre en enlaces afiliados.
- Los ocho productos originales de `products.js` no se modifican ni se reemplazan por la importación.

## Búsqueda pública de Mercado Libre

La búsqueda autenticada existente sigue separada de la importación CSV. No se usa un enlace público de publicación como si fuera un enlace afiliado, y no se atribuye comisión sin un enlace afiliado verificado.

## Despliegue

El servicio se define como recurso en el Blueprint raíz `render.yaml`. La importación agrega una tabla a la base de datos Neon ya configurada; no reemplaza el sitio estático ni la tabla de tokens OAuth.


## Recepción y registro de visitas (rama de prueba)

La rama `feature/conexia-llos-welcome-tracking` agrega:
- `POST /api/visits`: registra eventos anónimos mínimos de navegación y apertura del asistente.
- Tabla `conexia_visit_events`, creada automáticamente al primer evento.
- No almacena IP, user-agent, nombre, correo, teléfono ni contenido de mensajes.
- El identificador aleatorio se mantiene en `sessionStorage` y no persiste entre sesiones del navegador.

La interfaz de bienvenida se carga desde `visitor-widget.js`. Los enlaces oficiales de Messenger e Instagram quedan pendientes de configuración. Esta versión no envía mensajes ni conecta todavía el motor de LLOS; requiere integración posterior y pruebas antes de fusionar o desplegar.
