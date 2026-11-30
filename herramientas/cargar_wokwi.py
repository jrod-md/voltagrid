"""Sube el firmware de wokwi/ al Pico W simulado en Wokwi para VS Code.

Uso (con el simulador corriendo y su pestaña visible en VS Code):
    python herramientas/cargar_wokwi.py           # Pico -> EMQX Cloud (config.py)
    python herramientas/cargar_wokwi.py --local   # Pico -> broker local (sin EMQX)

Copia todos los .py de wokwi/ (menos config.example.py) por RFC2217 en el
puerto 4000 de wokwi.toml, arranca main.py sin reiniciar (en Wokwi para
VS Code un reset reinicia toda la simulación y borra los archivos) y se
desconecta. La consola del Pico se ve en la terminal "Wokwi Terminal" de
VS Code. No se queda conectado porque Wokwi no libera el puerto cuando una
conexión se corta y entonces ya no acepta otra.

Con --local se sube una copia de config.py que apunta al broker local de
Docker (host.wokwi.internal:1883, sin TLS ni usuario). config.py no cambia.
Requiere mpremote (pip install mpremote).
"""

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CARPETA = Path(__file__).resolve().parent.parent / "wokwi"
PUERTO = "port:rfc2217://localhost:4000"

# Valores de config.py que cambian en modo --local.
LOCAL = {
    "MQTT_BROKER": '"host.wokwi.internal"',
    "MQTT_PORT": "1883",
    "MQTT_SSL": "False",
    "MQTT_USER": "None",
    "MQTT_PASSWORD": "None",
}


def config_local(texto):
    """Devuelve config.py con el broker cambiado al local."""
    for nombre, valor in LOCAL.items():
        texto, cambios = re.subn(
            rf"^{nombre}\s*=.*$", f"{nombre} = {valor}", texto, flags=re.M
        )
        if not cambios:
            texto += f"\n{nombre} = {valor}\n"
    return texto


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--local", action="store_true", help="usar el broker local de Docker"
    )
    args = parser.parse_args()

    archivos = sorted(
        p.name for p in CARPETA.glob("*.py") if p.name != "config.example.py"
    )
    if "config.py" not in archivos:
        sys.exit("Falta wokwi/config.py (copia config.example.py y rellénalo)")
    base = [shutil.which("mpremote") or "mpremote"]
    if not shutil.which("mpremote"):
        base = [sys.executable, "-m", "mpremote"]

    with tempfile.TemporaryDirectory() as temporal:
        comando = base + ["connect", PUERTO]
        for nombre in archivos:
            origen = nombre
            if nombre == "config.py" and args.local:
                copia = Path(temporal) / "config.py"
                texto = (CARPETA / "config.py").read_text(encoding="utf-8")
                copia.write_text(config_local(texto), encoding="utf-8")
                origen = str(copia)
            comando += ["fs", "cp", origen, ":" + nombre, "+"]
        comando += ["exec", "--no-follow", "import main"]
        destino = "broker local" if args.local else "EMQX Cloud"
        print("Subiendo ({}):".format(destino), ", ".join(archivos))
        resultado = subprocess.run(
            comando, cwd=CARPETA, capture_output=True, text=True, timeout=120
        )
    salida = (resultado.stdout + resultado.stderr).strip()
    if resultado.returncode == 0:
        print("Listo: main.py corriendo. La consola está en la Wokwi Terminal de VS Code.")
        return
    if "failed to access" in salida or "could not" in salida.lower():
        sys.exit(
            "No se pudo conectar al Pico en localhost:4000.\n"
            "  - ¿Está corriendo el simulador? (Wokwi: Start Simulator)\n"
            "  - Si ya corre, Wokwi dejó el puerto trabado: cierra la pestaña\n"
            "    'Wokwi Simulator' y vuelve a correr Wokwi: Start Simulator."
        )
    sys.exit(salida or "mpremote falló (código {})".format(resultado.returncode))


if __name__ == "__main__":
    main()
