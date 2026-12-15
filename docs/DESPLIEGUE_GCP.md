# Despliegue en el servidor de GCP (pruebas)

El servidor `sade-servidor` (proyecto `sade-auditoria-dev`, zona `southamerica-west1-a`) ejecuta SADE con Docker en
`/home/sade/sade`, con `compose.yaml` + `compose.cloud.yaml`. El `.env` (secretos, `SIGEDA_HOST`, `SIGEDA_IP`, clave de
Anthropic) solo existe en el servidor. La máquina se enciende de lunes a viernes de 8 a. m. a 8 p. m. (hora de Lima).

## Requisitos en el equipo que despliega

- Google Cloud CLI (`gcloud`) con sesión iniciada en la cuenta que administra el proyecto: `gcloud auth login`.
- Conexión SSH por IAP (la regla de firewall solo permite SSH desde Google): siempre con `--tunnel-through-iap` y el
  usuario `sade` (los nombres de usuario de Windows que empiezan con un número no son válidos en Linux).

```bash
O="--project=sade-auditoria-dev --zone=southamerica-west1-a --tunnel-through-iap"
gcloud compute ssh sade@sade-servidor $O
```

## Actualizar el servidor con la rama actual

**Forma corta (Windows, PowerShell):** con los cambios guardados en un commit, `.\scripts\desplegar.ps1`. Verifica que
el servidor esté encendido, copia el código, respalda la base, reconstruye y muestra la salud de la API.

**Paso a paso:**

1. En el equipo de desarrollo, con los cambios ya guardados en un commit:

```bash
git archive --format=tar.gz -o sade.tar.gz HEAD
gcloud compute scp sade.tar.gz scripts/desplegar-servidor.sh sade@sade-servidor:/home/sade/ $O
gcloud compute ssh sade@sade-servidor $O --command="bash /home/sade/desplegar-servidor.sh"
```

2. `scripts/desplegar-servidor.sh` respalda la base (`/home/sade/respaldos/`), descomprime el código, reconstruye las
   imágenes (`migrate` construye la del backend; `frontend` la web), aplica las migraciones al levantar y muestra el
   estado, la versión de la base y la salud de la API.

Notas:
- `gcloud compute ssh --command` con comandos de varias líneas falla en Windows: escribir el script en un archivo (sin
  finales de línea de Windows) y ejecutarlo con `bash`.
- `gcloud compute scp` en Windows: usar rutas de Windows para los archivos locales y rutas absolutas en el servidor.
- Nunca `docker compose down -v` (borra los volúmenes con los datos).

## Subir a GitHub desde el servidor

La red de la oficina bloquea GitHub. El servidor tiene una llave de despliegue (`~/.ssh/github_sade`) con permiso de
escritura **solo** sobre este repositorio (GitHub → Settings → Deploy keys). Para subir la rama:

```bash
git bundle create sade.bundle mejoras-v0.2
gcloud compute scp sade.bundle sade@sade-servidor:/home/sade/ $O
gcloud compute ssh sade@sade-servidor $O --command="bash /home/sade/subir-github.sh"
```

`subir-github.sh` (en el servidor) actualiza un repositorio intermedio desde el paquete y hace `git push` de la rama.
