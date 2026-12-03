# Instalación en Windows con WSL2

Usa una distribución Ubuntu con WSL2 y Docker Engine con el complemento Compose v2. Docker Desktop es opcional. Mantén la copia del repositorio en el sistema de archivos Linux de WSL para evitar el coste de E/S en `/mnt/c`. El flujo utiliza CPU y admite el perfil de 16 GB de RAM indicado.

Desde Ubuntu, comprueba `docker version` y `docker compose version`. Sigue el [inicio local](../README.md#inicio-local). Si el puerto 3000 ya está ocupado, configura `FRONTEND_PORT` en `.env` y ajusta la URL de las pruebas. En una red con proxy TLS, usa el certificado raíz aprobado mediante un secreto BuildKit `registry_ca` para las compilaciones de frontend y backend. Conserva activada la validación TLS.

Compose instala Tesseract con español e inglés. `OCR_LANGUAGE=spa+eng` permite combinar ambos. Puedes verificar los paquetes con `docker compose exec -T worker tesseract --list-langs`.
