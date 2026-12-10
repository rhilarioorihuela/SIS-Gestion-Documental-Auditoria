# Despliegue y persistencia

Compose mantiene volúmenes para PostgreSQL, Redis, originales (`demo`, montado en `/storage`) y staging. El procedimiento completo de operación con la comisión, con HTTPS, cuentas, respaldos, actualización y rotación de secretos, está en [OPERACION_LOCAL.md](OPERACION_LOCAL.md). Las alternativas de nube están en [CLOUD_OPTIONS.md](CLOUD_OPTIONS.md).

```sh
bash scripts/backup.sh                                     # base + originales + SHA-256 + rotación
bash scripts/restore-db.sh backups/ARCHIVO.dump sigeda_restore_validacion
bash scripts/restore-storage.sh backups/sigeda-storage-ARCHIVO.tar.gz
```

`restore-db.sh` crea una base nueva y valida la migración, pgvector y el conteo de auditorías. No cambia la conexión de la aplicación. `restore-storage.sh` no sobrescribe objetos existentes, porque los objetos son inmutables y se nombran por su SHA-256. Para una instantánea coherente, respalde fuera del horario de carga.

## Variables relevantes

| Variable | Uso |
| --- | --- |
| `DEMO_MODE` | `true` siembra cuentas sintéticas. Use `false` con la comisión. |
| `AUTH_MODE` | `demo`, `local` (cuentas de SIGEDA) u `oidc` (pendiente). Si está vacía, depende de `DEMO_MODE`. |
| `JWT_SECRET` | Al menos 32 caracteres. Fuera de demo se rechaza el valor de ejemplo. |
| `SESSION_HOURS`, `MAX_FAILED_LOGINS`, `LOCKOUT_MINUTES` | Duración de la sesión y política de bloqueo. |
| `API_DOCS` | Expone `/api/docs`. Por defecto solo en demo. |
| `API_WORKERS` | Procesos de Uvicorn (2 por defecto). |
| `SIGEDA_HOST`, `SIGEDA_BIND` | Nombre o IP y dirección de escucha de Caddy en `compose.lan.yaml`. |

## Identidad y proveedores

- OIDC deberá validar la firma, el emisor, la audiencia, el vencimiento, la cuenta institucional y la membresía de la auditoría.
- Drive debe usar una credencial de solo lectura y una raíz aprobada por auditoría. Mantenga los tokens fuera del repositorio.
- OpenAI permanece deshabilitado. Antes de habilitarlo se requieren la aprobación de la auditoría, una política de minimización, presupuesto y medición del consumo.
