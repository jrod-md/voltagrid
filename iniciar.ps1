<#
.SYNOPSIS
  Levanta VoltaGrid (puente + base de datos + panel web) con Docker en un solo paso.

.EXAMPLE
  .\iniciar.ps1                       # con internet: EMQX Cloud + Adafruit IO (usa .env)
  .\iniciar.ps1 -Offline              # sin internet: broker MQTT local, sin Adafruit
  .\iniciar.ps1 -Offline -Simulador   # sin internet y sin Wokwi: estación simulada
  .\iniciar.ps1 -Logs                 # ver el registro del puente
  .\iniciar.ps1 -Detener              # apagar todo (los datos quedan en datos/)
  .\iniciar.ps1 -SinNavegador         # no abrir el panel en el navegador

  El panel solo se abre en el navegador si no estaba corriendo antes, para no
  llenar el navegador de pestañas al cambiar de modo.
#>
param(
    [switch]$Offline,
    [switch]$Simulador,
    [switch]$Logs,
    [switch]$Detener,
    [switch]$SinNavegador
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

# Si el panel ya estaba corriendo, el usuario ya lo tiene abierto.
$yaCorria = $false
try {
    Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "$Panel/api/estado" | Out-Null
    $yaCorria = $true
} catch { }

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

# Firmware de Wokwi: MicroPython + el código de wokwi/ ya instalado, así el Pico
# arranca main.py solo al darle Start Simulator. Se arma dentro de Docker.
$firmware = $false
if (-not $Simulador) {
    $argsFirmware = @()
    if ($Offline) { $argsFirmware = @("--local") }
    if (-not $Offline -and -not (Test-Path "wokwi\config.py")) {
        Write-Host "AVISO: falta wokwi\config.py (copia config.example.py con los datos de EMQX); no se armó el firmware de Wokwi." -ForegroundColor Yellow
    } else {
        Escribir-Paso "Armando el firmware de Wokwi..."
        docker compose @Usar run --rm --no-deps -v "${PSScriptRoot}\wokwi:/app/wokwi" puente python herramientas/armar_firmware.py @argsFirmware
        if ($LASTEXITCODE -eq 0) {
            $firmware = $true
        } else {
            Write-Host "AVISO: no se pudo armar el firmware de Wokwi (mira el mensaje de arriba)." -ForegroundColor Yellow
        }
    }
}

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
} elseif ($firmware) {
    Write-Host "Pico de Wokwi listo: en VS Code, Ctrl+Shift+P -> Wokwi: Start Simulator"
    Write-Host "  (si ya estaba corriendo, cierra la pestaña Wokwi Simulator y vuelve a arrancarlo)"
}
Write-Host ""
Write-Host "Registro: .\iniciar.ps1 -Logs    Apagar: .\iniciar.ps1 -Detener"
if (-not $SinNavegador -and -not $yaCorria) { Start-Process $Panel }
