# Despliegue y persistencia

Compose mantiene volúmenes para PostgreSQL, Redis, originales locales y staging. Los respaldos de PostgreSQL requieren su copia correspondiente del volumen `demo` si incluyen documentos cargados localmente. Para una instantánea coherente, pausa las escrituras y el worker durante el respaldo de ambos conjuntos y valida sus SHA-256 después de restaurar.

```sh
bash scripts/backup-db.sh
bash scripts/restore-db.sh backups/ARCHIVO.dump sigeda_restore_validacion
```

El segundo comando crea una base nueva, valida la migración, pgvector y el conteo de auditorías. Rechaza nombres de destino fuera del prefijo de restauración y falla si ya existe una base con ese nombre. No cambia la conexión de la aplicación. Los roles deben existir en el clúster de restauración. El dump y los archivos de evidencia deben almacenarse con permisos restringidos. Redis puede reconstruirse mediante reenvío de jobs pendientes.

## Paso hacia una VM

Conserva PostgreSQL 17 con pgvector, Redis y un worker separado. Usa TLS, identidades, gestor de secretos, discos persistentes y respaldos verificados. Configura un proxy con límites de tamaño y tiempo coherentes con las pruebas de carga. Las credenciales de demostración y la publicación local de Compose son exclusivas del entorno sintético. Con `DEMO_MODE=false`, SIGEDA bloquea la autenticación hasta incorporar OIDC.

## Identidad y proveedores

- Google OIDC deberá validar firma, emisor, audiencia, vencimiento, vínculo con cuenta institucional y membresía de auditoría. La autorización documental usa un flujo separado.
- Drive debe usar una credencial de solo lectura y una raíz aprobada por auditoría. El adaptador verifica pertenencia antes de descargar bloques. Está pendiente el flujo de configuración OAuth, inventario de carpetas y conciliación UI. Mantén los tokens fuera del repositorio.
- OpenAI se mantiene deshabilitado. El contrato utiliza `OPENAI_API_KEY`, `OPENAI_MODEL` y `EMBEDDING_MODEL`. Antes de habilitarlo hacen falta aprobación de la auditoría, política de minimización, presupuesto y medición del consumo. La facturación depende del modelo y uso; una suscripción de ChatGPT es independiente del servicio API.
