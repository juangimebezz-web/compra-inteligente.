# CONEXIA · Registro de visitas y bienvenida

Esta rama agrega una primera capa de recepción para visitantes, sin modificar el sitio publicado ni habilitar despliegues.

## Qué incluye
- Registro mínimo de eventos de visita y apertura del asistente en la API.
- Identificador aleatorio temporal guardado en `sessionStorage`; no se usa una cookie persistente.
- Atribución opcional por `utm_source`, `utm_medium` y `utm_campaign`.
- Registro de la ruta visitada y solo el dominio del referente, sin guardar la URL completa.
- Un saludo visible de Conexia con acceso al catálogo.
- Enlaces de Messenger e Instagram configurables cuando se conozcan las URLs oficiales.

## Qué no incluye todavía
- No envía mensajes privados automáticamente.
- No conecta todavía el chat con el motor de IA de LLOS.
- No guarda nombres, correos, teléfonos ni el texto de mensajes.
- No atribuye ventas ni comisiones; solo registra visitas e interacciones de la web.

## Activación posterior
La API requiere desplegar esta rama por separado para que `POST /api/visits` exista. El widget se incluye desde la web, pero no se debe fusionar ni desplegar hasta completar la conexión con LLOS, configurar los enlaces oficiales de Meta, revisar privacidad y probar en preview.

Configurar en la página, antes de cargar `visitor-widget.js`:

```js
window.CONEXIA_CONTACT_CHANNELS = {
  messenger: "https://m.me/ID_DE_LA_PAGINA",
  instagram: "https://ig.me/m/USUARIO"
};
```

No reemplazar los valores de ejemplo sin confirmar las URLs reales.
