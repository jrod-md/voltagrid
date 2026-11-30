<#
.SYNOPSIS
  Levanta VoltaGrid (puente + base de datos + panel web) con Docker en un solo paso.

.EXAMPLE
  .\iniciar.ps1                       # con internet: EMQX Cloud + Adafruit IO (usa .env)
  .\iniciar.ps1 -Offline              # sin internet: broker MQTT local, sin Adafruit
  .\iniciar.ps1 -Offline -Simulador   # sin internet y sin Wokwi: estación simulada
  .\iniciar.ps1 -Logs                 # ver el registro del puente
  .\iniciar.ps1 -Detener              # apagar todo (los datos quedan en datos/)
#>
param(
    [switch]$Offline,
    [switch]$Simulador,
    [switch]$Logs,
    [switch]$Detener
)

# Docker escribe su progreso en stderr: los errores se revisan con $LASTEXITCODE.
$ErrorActionPreference = "Continue"
Set-Location -LiteralPath $PSScriptRoot
$Panel = "http://127.0.0.1:8080"

function Escribir-Paso($texto) { Write-Host "==> $texto" -ForegroundColor Cyan }
function Salir-Con-Error($texto) { Write-Host "ERROR: $texto" -ForegroundColor Red; exit 1 }

function Docker-Listo {
    docker info --format "{{.ServerVersion}}" *> $null
    return ($LASTEXITCODE -eq 0)
}

function Esperar-Docker {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        Salir-Con-Error "Docker no está instalado. Instala Docker Desktop: https://www.docker.com/products/docker-desktop/"
    }
    if (Docker-Listo) { return }
    $escritorio = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
    if (Test-Path $escritorio) {
        Escribir-Paso "Abriendo Docker Desktop..."
        Start-Process $escritorio
    }
    for ($i = 0; $i -lt 90; $i++) {
        Start-Sleep -Seconds 2
        if (Docker-Listo) { return }
    }
    Salir-Con-Error "Docker no respondió. Abre Docker Desktop y vuelve a correr el script."
}

$Archivos = @("-f", "compose.yml", "-f", "compose.offline.yml")
$Todo = $Archivos + @("--profile", "simulador")

if ($Detener) {
    Esperar-Docker
    Escribir-Paso "Apagando VoltaGrid..."
    docker compose @Todo down --remove-orphans
    exit $LASTEXITCODE
}

if ($Logs) {
    docker compose @Todo logs -f --tail 50
    exit $LASTEXITCODE
}

if ($Simulador -and -not $Offline) {
    Salir-Con-Error "-Simulador va con -Offline: .\iniciar.ps1 -Offline -Simulador"
}

if (-not $Offline -and -not (Test-Path ".env")) {
    Salir-Con-Error ("Falta el archivo .env con EMQX_HOST, EMQX_PORT, EMQX_USUARIO, EMQX_CLAVE, " +
        "AIO_USUARIO y AIO_CLAVE. Sin internet usa: .\iniciar.ps1 -Offline")
}

Esperar-Docker
New-Item -ItemType Directory -Force -Path "datos" | Out-Null

if ($Offline) {
    $Usar = $Archivos
    if ($Simulador) { $Usar = $Todo }
    $modo = "sin internet (broker local)"
} else {
    $Usar = @("-f", "compose.yml")
    $modo = "con internet (EMQX Cloud + Adafruit IO)"
}

Escribir-Paso "Levantando VoltaGrid $modo..."
# Se bajan primero los servicios del otro modo para no dejar nada viejo corriendo.
docker compose @Todo down --remove-orphans *> $null
docker compose @Usar up -d --build
if ($LASTEXITCODE -ne 0) { Salir-Con-Error "docker compose falló (mira el mensaje de arriba)." }

Escribir-Paso "Esperando el panel web..."
$listo = $false
for ($i = 0; $i -lt 30; $i++) {
    try {
        Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "$Panel/api/estado" | Out-Null
        $listo = $true
        break
    } catch { Start-Sleep -Seconds 1 }
}
if (-not $listo) { Salir-Con-Error "El panel no respondió. Revisa: .\iniciar.ps1 -Logs" }

Write-Host ""
Write-Host "VoltaGrid está corriendo $modo" -ForegroundColor Green
Write-Host "  Panel web:  $Panel"
if ($Offline) { Write-Host "  Broker:     127.0.0.1:1883 (sin TLS)" }
Write-Host ""
if ($Simulador) {
    Write-Host "La estación simulada ya está publicando datos."
} else {
    $bandera = ""
    if ($Offline) { $bandera = " --local" }
    Write-Host "Para conectar el Pico de Wokwi (VS Code):"
    Write-Host "  1. Wokwi: Start Simulator  (Ctrl+Shift+P)"
    Write-Host "  2. python herramientas/cargar_wokwi.py$bandera"
}
Write-Host ""
Write-Host "Registro: .\iniciar.ps1 -Logs    Apagar: .\iniciar.ps1 -Detener"
Start-Process $Panel
