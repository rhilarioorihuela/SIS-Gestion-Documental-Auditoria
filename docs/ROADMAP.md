# Hoja de ruta

| Prioridad | Entrega y criterio de aceptación | Medición |
| --- | --- | --- |
| 1 | **Piloto en la LAN:** despliegue con `compose.lan.yaml` y ejecución de las pruebas pendientes en el servidor ([TEST_RESULTS](TEST_RESULTS.md#pendiente-de-ejecutar-en-el-servidor)). Migración de los Excel y respaldo diario verificado. | Servicios saludables, restauración probada y tiempo de recuperación |
| 2 | **Conciliación histórica:** carga de originales autorizados (concilia por SHA-256) y revisión de las relaciones `importada` hasta confirmarlas o rechazarlas. Atención de las advertencias de fechas del EP-MC. | Relaciones revisadas / 840, documentos con original / 745 |
| 3 | **OIDC y MFA** con la identidad institucional. Vinculación de cuentas existentes por correo. | Casos de autorización cubiertos |
| 4 | **Nube** según [CLOUD_OPTIONS](CLOUD_OPTIONS.md): VM con Compose y luego base gestionada. Adaptador de almacenamiento de objetos. | Costo mensual real y RPO/RTO |
| 5 | **Drive en solo lectura y OpenAI** con autorización, cuotas y minimización. Cada cita se valida contra fragmentos existentes y la revisión sigue siendo humana. | Precisión en una muestra revisada y costo por evaluación |
| 6 | OCR de imágenes, RAR, paquetes anidados y cargas grandes con reanudación. | Tiempo por página y pico de RAM/disco |
