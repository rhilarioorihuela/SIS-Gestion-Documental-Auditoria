# Opciones para llevar SIGEDA a la nube

La documentación de auditoría es información reservada. Antes de elegir un proveedor confirme con el área legal y de seguridad: (1) si la normativa interna permite alojarla fuera de la entidad, (2) en qué región pueden residir los datos, (3) si existe un convenio o contrato marco con el proveedor (Google Workspace, Microsoft o PerúCompras) y (4) quién administrará la cuenta y la facturación. **No cree recursos facturables sin esa autorización.**

## Alternativas

| Opción | Descripción | Ventajas | Cuidados |
| --- | --- | --- | --- |
| **1. VM con el mismo Compose** (GCP Compute Engine, Azure VM, AWS EC2) | Una VM Linux con Docker que ejecuta `compose.yaml` y un Caddy con certificado público o IAP. | Es el mismo artefacto probado en local, la migración es casi directa y el costo es predecible. | La administración del SO, los parches y los respaldos siguen a cargo del equipo. Cifre el disco y use snapshots. No publique el puerto 443 a Internet sin SSO y MFA. |
| **2. VM + servicios gestionados** | La API y el worker en una VM o en contenedores. PostgreSQL gestionado con pgvector (Cloud SQL, Azure Database for PostgreSQL Flexible Server o RDS) y originales en almacenamiento de objetos (GCS, Blob, S3). | Respaldos automáticos con PITR, alta disponibilidad opcional y menos operación de la base. | Requiere un adaptador de almacenamiento de objetos (el código ya separa `storage.py`). Verifique que la versión gestionada admita `vector` y `pg_trgm` y que los roles permitan RLS (sí lo hacen en los tres proveedores). |
| **3. Contenedores serverless** (Cloud Run, Azure Container Apps) | API y frontend sin servidor; worker como job o servicio con CPU siempre asignada. | Escala a cero y no hay SO que mantener. | El OCR y los ZIP necesitan disco temporal y tiempos largos. Redis gestionado y el acceso privado a la base suman costo y complejidad. Conviene solo cuando el uso sea intermitente y la arquitectura ya esté estable. |

**Recomendación:** empezar con la **opción 1** en la región autorizada más cercana (por ejemplo, `southamerica-west1` en Santiago o `brazilsouth`). Si la residencia de datos lo exige, use un proveedor local. Cuando crezcan el volumen o la cantidad de comisiones, pase a la **opción 2** moviendo primero PostgreSQL y luego los originales.

## Requisitos previos a la nube

1. **Identidad institucional:** implementar `AUTH_MODE=oidc` con Google Workspace o Entra ID y MFA. Las cuentas locales no deben exponerse a Internet.
2. **Acceso de red:** usar IAP o VPN, o restringir por IP de la entidad. Mantener la base sin IP pública.
3. **Secretos:** usar Secret Manager o Key Vault en lugar de `.env`.
4. **Respaldos:** snapshots diarios del disco o PITR de la base, con copia en otra región si la política lo permite. Probar la restauración.
5. **Observabilidad:** registros centralizados sin contenido documental y alertas de disponibilidad y espacio en disco.

## Orden de magnitud de costos (a verificar)

Estime el costo con la calculadora oficial del proveedor y con el tipo de cambio del día. Los factores son: una VM de 4 vCPU y 16 GB, 100 a 500 GB de disco SSD, snapshots y tráfico de salida. Una base gestionada pequeña con HA duplica aproximadamente el costo de la instancia. No se incluyen cifras aquí porque los precios cambian y dependen del convenio institucional.

## Ruta de migración desde local

1. `bash scripts/backup.sh` en el servidor local.
2. Aprovisione la VM y copie el repositorio y un `.env` nuevo, con secretos distintos de los locales.
3. `docker compose up -d db` y luego `scripts/restore-db.sh` sobre una base de prueba. Valide los conteos y renombre la base.
4. Restaure `/storage` con `scripts/restore-storage.sh` y verifique los SHA-256 desde **Repositorio**.
5. Levante el resto de servicios, configure el DNS y el certificado, y congele el servidor local en solo lectura durante una semana de transición.
