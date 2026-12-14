# Comprá Inteligente — API de catálogo

Servicio independiente para consultar publicaciones públicas de Mercado Libre Argentina (sitio MLA).

## Endpoints

- `GET /health`: estado del servicio.
- `GET /api/catalog/search?q=ventilador&limit=30&offset=0`: búsqueda pública paginada.
- Parámetro opcional `category`: ID de categoría de Mercado Libre.

## Límites y seguridad

- Máximo 50 resultados por consulta y offset máximo 1000.
- Caché temporal en memoria de 60 segundos.
- CORS limitado al sitio público de Comprá Inteligente.
- No requiere credenciales ni almacena tokens.
- Los resultados se marcan explícitamente como no afiliados. Nunca se debe usar `permalink` como enlace de afiliado.
- Los ocho productos afiliados actuales permanecen en `products.js`; esta API no los modifica.

## Despliegue

El servicio se define como recurso nuevo en el Blueprint raíz `render.yaml`. No reemplaza ni modifica el sitio estático existente.
