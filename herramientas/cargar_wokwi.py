"""Sube el firmware de wokwi/ al Pico W simulado en Wokwi para VS Code.

Uso (con el simulador corriendo y su pestaña visible en VS Code):
    python herramientas/cargar_wokwi.py

Copia todos los .py de wokwi/ (menos config.example.py) por RFC2217 en el
puerto 4000 de wokwi.toml y luego arranca main.py sin reiniciar: en Wokwi
para VS Code un reset reinicia toda la simulación y borra los archivos.
El script queda conectado mostrando la consola del Pico; Ctrl+C lo detiene.
Requiere mpremote (pip install mpremote).
"""

import shutil
import subprocess
import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent.parent / "wokwi"
PUERTO = "port:rfc2217://localhost:4000"


def main():
    archivos = sorted(
        p.name for p in CARPETA.glob("*.py") if p.name != "config.example.py"
    )
    if "config.py" not in archivos:
        sys.exit("Falta wokwi/config.py (copia config.example.py y rellénalo)")
    base = [shutil.which("mpremote") or "mpremote"]
    if not shutil.which("mpremote"):
        base = [sys.executable, "-m", "mpremote"]
    comando = base + ["connect", PUERTO]
    for nombre in archivos:
        comando += ["fs", "cp", nombre, ":" + nombre, "+"]
    comando += ["exec", "import main"]
    print("Subiendo:", ", ".join(archivos))
    sys.exit(subprocess.call(comando, cwd=CARPETA))


if __name__ == "__main__":
    main()
