# Publica en el servidor de pruebas (https://sade-ade.lat) la versión guardada en el último commit.
# Uso, desde la carpeta del proyecto en PowerShell:   .\scripts\desplegar.ps1
# Requisitos: Git y Google Cloud CLI (gcloud) con sesión iniciada en la cuenta del proyecto (gcloud auth login).
# Detalle en docs/DESPLIEGUE_GCP.md. El servidor respalda su base antes de actualizar.

$ErrorActionPreference = 'Continue'
$root = Split-Path $PSScriptRoot -Parent
$project = 'sade-auditoria-dev'
$zone = 'southamerica-west1-a'
$options = @("--project=$project", "--zone=$zone", '--tunnel-through-iap', '--quiet')
$work = Join-Path $env:TEMP 'sade-despliegue'
New-Item -ItemType Directory -Force $work | Out-Null

# gcloud: el de la ruta del sistema o el de las carpetas de instalación habituales.
$gcloud = (Get-Command gcloud -ErrorAction SilentlyContinue).Source
if (-not $gcloud) {
    $gcloud = @("$env:LOCALAPPDATA\Google\google-cloud-sdk\bin\gcloud.cmd",
                "$env:LOCALAPPDATA\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd",
                "${env:ProgramFiles(x86)}\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $gcloud) {
    Write-Host 'No se encontró Google Cloud CLI (gcloud). Instálelo y ejecute: gcloud auth login (ver docs/DESPLIEGUE_GCP.md).'
    exit 1
}

if (git -C $root status --porcelain) {
    Write-Warning 'Hay cambios sin guardar en un commit: solo se publica lo guardado en el último commit.'
}
$state = & $gcloud compute instances describe sade-servidor --project=$project --zone=$zone --format='value(status)' 2>$null
if (-not $state) {
    # Sin respuesta: casi siempre es la sesión de Google Cloud vencida (no el servidor apagado).
    Write-Host 'No se pudo consultar el servidor: la sesión de Google Cloud venció o no hay conexión.'
    Write-Host 'Inicie sesión con: gcloud auth login   (y vuelva a ejecutar este script)'
    exit 1
}
if ($state -ne 'RUNNING') {
    Write-Host "El servidor está apagado ($state). Se enciende solo de lunes a viernes de 8 a. m. a 8 p. m."
    Write-Host "Para encenderlo ahora: gcloud compute instances start sade-servidor --project=$project --zone=$zone"
    exit 1
}

Write-Host "Publicando el commit $(git -C $root log --oneline -1)…"
git -C $root archive --format=tar.gz -o "$work\sade.tar.gz" HEAD
$script = (Get-Content "$root\scripts\desplegar-servidor.sh" -Raw -Encoding UTF8) -replace "`r", ''   # Linux no acepta finales de Windows
[IO.File]::WriteAllText("$work\desplegar-servidor.sh", $script)

for ($try = 1; $try -le 3; $try++) {   # la conexión por IAP a veces se corta: se reintenta
    & $gcloud compute scp "$work\sade.tar.gz" "$work\desplegar-servidor.sh" sade@sade-servidor:/home/sade/ @options 2>$null
    if ($LASTEXITCODE -eq 0) { break }
    Start-Sleep 5
}
if ($LASTEXITCODE -ne 0) { Write-Host 'No se pudo copiar el código al servidor. Intente de nuevo en un minuto.'; exit 1 }
& $gcloud compute ssh sade@sade-servidor @options --command='bash /home/sade/desplegar-servidor.sh' 2>$null
Remove-Item "$work\sade.tar.gz" -ErrorAction SilentlyContinue
Write-Host 'Listo: revise https://sade-ade.lat'
