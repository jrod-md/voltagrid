"""Arma wokwi/voltagrid.uf2: MicroPython + el código de wokwi/ ya instalado.

Uso:
    python herramientas/armar_firmware.py           # Pico -> EMQX Cloud (config.py)
    python herramientas/armar_firmware.py --local   # Pico -> broker local de Docker

El .uf2 resultante es el firmware oficial de MicroPython para el Pico W más
un sistema de archivos littlefs con todos los .py de wokwi/. Wokwi lo carga
al darle "Start Simulator" y el Pico arranca main.py solo, igual que un Pico
real con el código ya grabado. No hace falta mpremote.

iniciar.ps1 lo corre dentro de Docker, así que no se necesita Python local.
Requiere littlefs-python.
"""

import argparse
import struct
import sys
from pathlib import Path

from littlefs import LittleFS

RAIZ = Path(__file__).resolve().parent.parent
CARPETA = RAIZ / "wokwi"
BASE = CARPETA / "RPI_PICO_W-20260824-v1.29.0.uf2"
SALIDA = CARPETA / "voltagrid.uf2"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cargar_wokwi import config_local  # noqa: E402  (necesita el sys.path de arriba)

# Sistema de archivos del Pico W con MicroPython 1.29, leído del propio Pico
# (rp2.Flash: 212 bloques de 4096 bytes al final de los 2 MB de flash;
# superbloque littlefs v2.1 con name_max 255).
BLOQUE = 4096
BLOQUES = 212
INICIO_FS = 0x10000000 + 2 * 1024 * 1024 - BLOQUES * BLOQUE

# Formato UF2 (https://github.com/microsoft/uf2).
UF2_MAGIA = (0x0A324655, 0x9E5D5157, 0x0AB16F30)
UF2_FAMILIA_RP2040 = 0xE48BFF56
UF2_FLAG_FAMILIA = 0x00002000
UF2_DATOS = 256


def archivos(local):
    """Devuelve {nombre: bytes} con lo que va al Pico."""
    salida = {}
    for ruta in sorted(CARPETA.glob("*.py")):
        if ruta.name in ("config.py", "config.example.py"):
            continue
        salida[ruta.name] = ruta.read_bytes()
    config = CARPETA / "config.py"
    if config.exists():
        texto = config.read_text(encoding="utf-8")
    elif local:
        # Sin internet no hay credenciales que poner: basta la plantilla.
        texto = (CARPETA / "config.example.py").read_text(encoding="utf-8")
    else:
        sys.exit(
            "Falta wokwi/config.py con los datos de EMQX "
            "(copia config.example.py). Sin internet usa --local."
        )
    if local:
        texto = config_local(texto)
    salida["config.py"] = texto.encode("utf-8")
    return salida


def imagen_littlefs(contenido):
    """Arma la imagen del sistema de archivos tal como la monta MicroPython."""
    fs = LittleFS(
        block_size=BLOQUE,
        block_count=BLOQUES,
        read_size=32,
        prog_size=32,
        lookahead_size=32,
        name_max=255,
        disk_version=0x00020001,
    )
    for nombre, datos in contenido.items():
        with fs.open(nombre, "wb") as archivo:
            archivo.write(datos)
    return bytes(fs.context.buffer)


def bloques_uf2(imagen, direccion):
    """Convierte la imagen en bloques UF2 (se saltan los trozos vacíos)."""
    trozos = []
    for desplazamiento in range(0, len(imagen), UF2_DATOS):
        datos = imagen[desplazamiento:desplazamiento + UF2_DATOS]
        if datos.count(0xFF) == len(datos):
            continue
        trozos.append((direccion + desplazamiento, datos.ljust(UF2_DATOS, b"\xff")))
    salida = bytearray()
    for numero, (destino, datos) in enumerate(trozos):
        salida += struct.pack(
            "<IIIIIIII",
            UF2_MAGIA[0], UF2_MAGIA[1], UF2_FLAG_FAMILIA, destino,
            UF2_DATOS, numero, len(trozos), UF2_FAMILIA_RP2040,
        )
        salida += datos
        salida += b"\x00" * (476 - UF2_DATOS)
        salida += struct.pack("<I", UF2_MAGIA[2])
    return bytes(salida)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--local", action="store_true", help="Pico conectado al broker local de Docker"
    )
    parser.add_argument(
        "--salida", type=Path, default=SALIDA, help="dónde escribir el .uf2 (para pruebas)"
    )
    args = parser.parse_args()

    if not BASE.exists():
        sys.exit("Falta el firmware base de MicroPython: wokwi/" + BASE.name)
    contenido = archivos(args.local)
    imagen = imagen_littlefs(contenido)
    firmware = BASE.read_bytes() + bloques_uf2(imagen, INICIO_FS)
    args.salida.write_bytes(firmware)
    destino = "broker local" if args.local else "EMQX Cloud"
    print("Firmware listo ({}): {} con {}".format(
        destino, args.salida.name, ", ".join(sorted(contenido))))


if __name__ == "__main__":
    main()
