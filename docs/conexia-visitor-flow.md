# CONEXIA · Bienvenida, chat público y analítica opcional

Esta rama prepara una experiencia de atención para visitantes. Los cambios siguen en revisión y no modifican el sitio publicado.

## Flujo de bienvenida
- El widget presenta un saludo de LLOS y puede abrirse automáticamente después de 1,2 segundos.
- La persona puede cerrar el chat y continuar navegando.
- El chat envía mensajes al proxy de la API de CONEXIA y éste se conecta con el endpoint público aislado de LLOS.
- El historial del chat vive sólo en memoria de la página; el proxy descarta respuestas de asistente reenviadas por el navegador y conserva hasta cuatro mensajes escritos por el visitante para dar contexto.
- El chat no utiliza recuerdos privados, herramientas del panel, ni acciones externas.

## Analítica opcional
- Antes de registrar visitas o clics, el widget solicita consentimiento explícito.
- Si la persona rechaza, el chat y el catálogo siguen funcionando, pero no se envían eventos analíticos.
- La elección se guarda en el almacenamiento local del navegador.
- El identificador analítico aleatorio se crea sólo después de aceptar. El chat usa otro identificador temporal en memoria.
- Con consentimiento pueden registrarse page_view, chat_open, catalog_click y contact_click, junto con UTM, ruta y dominio de referencia.
- No se guardan en esta analítica IP, agente de usuario, nombre, correo, teléfono ni texto de chat.
- La API aplica límites de solicitudes por sesión y por proceso.

## Catálogo y afiliación
- El endpoint público sólo ofrece los ocho productos incluidos en api/public_affiliate_catalog.json.
- La validación del dominio meli.la no prueba que un enlace atribuya una comisión. Cada enlace debe verificarse desde la cuenta y las herramientas oficiales del programa de afiliados antes de publicarse.
- El JSON es una copia curada de productos del catálogo del sitio y debe mantenerse sincronizado con products.js.

## Canales externos
- Messenger e Instagram se mostrarán sólo cuando se configuren URLs oficiales confirmadas en window.CONEXIA_CONTACT_CHANNELS.
- Una visita a la web no autoriza mensajes privados automáticos. La persona debe iniciar o aceptar el contacto en la plataforma correspondiente.
- Esta rama no integra Business Suite ni envía DMs.

## Pendientes antes de producción
1. Retención de 30 días implementada en código: la API purga al recibir eventos y el workflow purge-conexia-analytics.yml solicita una purga diaria (04:23 UTC). Antes de producción configurar el mismo secreto CONEXIA_ANALYTICS_PURGE_TOKEN en GitHub Actions y en Render API, ejecutar una purga manual de prueba y verificar el resultado.
2. Confirmar y configurar los enlaces oficiales de Messenger e Instagram.
3. Verificar individualmente los ocho enlaces en el programa de afiliados; no asumir comisión por el dominio corto.
4. Ejecutar las pruebas de CI y probar chat, consentimiento, rechazo y CORS en preview.
5. Configurar los secretos de conexión en Render sólo con autorización específica del usuario.

No fusionar ni desplegar esta rama sin autorización expresa.
