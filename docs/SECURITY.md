# Seguridad

## Activos y amenazas

| Activo | Amenaza principal | Control en 0.2 |
| --- | --- | --- |
| Documentación de auditoría (originales, fragmentos, matriz) | Acceso de personas ajenas a la comisión o a otra auditoría | Membresía por auditoría en la API y RLS en PostgreSQL por `sigeda.audit_id` en cada transacción. Claves foráneas compuestas `(audit_id, id)`. |
| Cuentas | Adivinación de contraseñas, reutilización de sesiones | scrypt (N=2^15), política de contraseñas, bloqueo tras 5 fallos, límite de intentos por IP, JWT con `iss`, `aud` y `tv` revocable. |
| Integridad de la evidencia | Alteración o pérdida de originales | Almacenamiento direccionado por SHA-256, versiones, ocurrencias y respaldo con suma de verificación. |
| Trazabilidad | Borrado o alteración de la bitácora | `audit_logs` y `security_events` solo admiten inserción para el rol de aplicación (`REVOKE UPDATE, DELETE`). |
| Confidencialidad en la red | Captura de tráfico en la LAN | HTTPS con Caddy; PostgreSQL y Redis en una red Docker interna sin puertos publicados. |
| Secretos | Credenciales por defecto o filtradas | `scripts/init-env.sh` genera secretos aleatorios. La API no arranca fuera del modo demo con un `JWT_SECRET` conocido o de menos de 32 caracteres. |

## Controles

- **Autenticación:** con `AUTH_MODE=local`, la administración da de alta las cuentas, que reciben una contraseña temporal y deben cambiarla en el primer ingreso. Mientras no la cambien, la API solo permite `/auth/me`, `/auth/password` y `/auth/logout`. Los hashes heredados se aceptan y se actualizan al ingresar.
- **Revocación:** al cambiar o restablecer la contraseña, al desactivar la cuenta o al cerrar la sesión se incrementa `token_version`, lo que invalida todos los JWT emitidos.
- **Autorización:** solo la administración crea auditorías y cuentas. La jefatura gestiona a los integrantes. RLS aplica el aislamiento aunque exista un error en la API. Las migraciones usan `sigeda_admin`; la aplicación usa `sigeda_app`, sin privilegios DDL.
- **Entradas:** límite de carga (`MAX_UPLOAD_MB`), ZIP con límites de tamaño, cantidad y rutas. Los documentos y fragmentos se tratan como datos, nunca como instrucciones.
- **Cabeceras:** CSP restrictiva, `X-Frame-Options DENY`, `nosniff`, `Referrer-Policy no-referrer`, Permissions-Policy, HSTS en Caddy y `Cache-Control: no-store` en la API.
- **Registros:** método, ruta, estado, duración e ID de solicitud. Nunca cuerpos, contraseñas, tokens ni contenido documental. Los eventos de seguridad (ingresos, bloqueos y cambios de cuentas) se consultan en **Usuarios**.
- **Proveedores externos:** OpenAI y Google Drive están deshabilitados. Solo deben activarse con autorización explícita, alcance acordado y minimización de datos.

## Pendientes y riesgos aceptados

- **OIDC/SSO institucional y MFA** (Google Workspace o Entra ID): previstos antes de cualquier exposición fuera de la LAN.
- **Cifrado en reposo:** depende del disco del servidor. Use BitLocker o LUKS en el volumen de Docker y cifre los respaldos externos.
- **Límite de intentos por IP en memoria:** es por proceso y se reinicia con la API. El bloqueo por cuenta sí persiste en la base de datos.
- **Antivirus de cargas:** no se analiza malware. Los archivos no se ejecutan ni se sirven en línea (se descargan como adjuntos).
- **Separación de funciones del administrador del servidor:** quien opera Docker tiene acceso a la base y a los originales. Restrinja el acceso al servidor.

## Reporte de incidentes

Ante una sospecha de acceso indebido: desactive la cuenta en **Usuarios** y rote `JWT_SECRET` para cerrar todas las sesiones. Conserve `docker compose logs` y exporte `security_events` antes de reiniciar. Informe a la jefatura de comisión y al área de seguridad de la información.
