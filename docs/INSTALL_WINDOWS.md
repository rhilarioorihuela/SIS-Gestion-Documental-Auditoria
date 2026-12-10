# Instalación en Windows con WSL2

1. Abra PowerShell como administrador y ejecute `wsl --install -d Ubuntu-24.04`. Reinicie el equipo si se lo pide. Verifique la instalación con `wsl -l -v` (debe indicar la versión 2). Se requiere la virtualización habilitada en la BIOS.
2. En Ubuntu, instale Docker Engine y el complemento Compose v2 siguiendo la guía oficial de Docker para Ubuntu. Agregue su usuario al grupo `docker`. Docker Desktop es opcional y requiere licencia en organizaciones grandes.
3. Copie el repositorio dentro del sistema de archivos de Linux (por ejemplo, `~/sigeda`), no en `/mnt/c`, para evitar la lentitud de E/S.
4. Siga el [README](../README.md): modo comisión con `scripts/init-env.sh` o modo demostración.

## Acceso desde otros equipos de la LAN

WSL2 usa una red NAT. Para que la comisión acceda a Caddy:

- En Windows 11 22H2 o posterior, active la red espejada creando `%UserProfile%\.wslconfig` con `[wsl2]` y `networkingMode=mirrored`. Luego ejecute `wsl --shutdown`.
- Permita el puerto 443 en el firewall de Windows solo desde la subred de la comisión: `New-NetFirewallRule -DisplayName SIGEDA -Direction Inbound -Protocol TCP -LocalPort 443 -RemoteAddress <subred>/24 -Action Allow`.
- Configure WSL y Docker para que se inicien con Windows (tarea programada `wsl -d Ubuntu-24.04 -u root service docker start`), o use un servidor Ubuntu dedicado, que es la opción recomendada.

## Redes con inspección TLS

Si la red reemplaza los certificados (error `SELF_SIGNED_CERT_IN_CHAIN`), no desactive la validación TLS. Para compilar las imágenes, entregue el certificado raíz aprobado mediante el secreto BuildKit `registry_ca`. Para npm local, use `NODE_OPTIONS=--use-system-ca`.

Compose instala Tesseract con español e inglés. Con `OCR_LANGUAGE=spa+eng` se combinan ambos idiomas. Verifique los paquetes con `docker compose exec -T worker tesseract --list-langs`.
