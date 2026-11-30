"""Compara lo que muestra Adafruit IO con lo que guardó el puente en SQLite.

Uso (con VoltaGrid corriendo con internet):
    docker compose exec puente python herramientas/verificar_adafruit.py
    docker compose exec puente python herramientas/verificar_adafruit.py --comando

Para cada feed lee el último dato de Adafruit IO por su API y busca en la
base una lectura (o evento) de esos mismos segundos con el mismo valor.
También revisa que cada bloque del dashboard esté enlazado a su feed.
Con --comando además publica "solar_off" en el feed `comandos` (deja la
estación en modo normal) y espera el ack del Pico en la tabla comandos.

Usa AIO_USUARIO y AIO_CLAVE del entorno del puente; nunca los imprime.
Sale con código 1 si algo no coincide.
"""

import argparse
import json
import os
import sqlite3
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend.adafruit import texto_evento  # noqa: E402
from herramientas.dashboard_adafruit import (  # noqa: E402
    BLOQUES,
    DASHBOARD,
    problemas,
)

API = "https://io.adafruit.com/api/v2/{usuario}/feeds/{feed}/data"

# feed de Adafruit -> columna de la tabla lecturas
COLUMNAS = {
    "solar-kw": "solar_kw",
    "edificio-kw": "edificio_kw",
    "carga-total-kw": "total_kw",
    "bahia-a-soc": "a_soc",
    "bahia-b-soc": "b_soc",
    "temperatura": "temp_c",
    "estado": "estado",
}
# El puente manda a Adafruit la última lectura cada 20 s: se busca hacia atrás.
VENTANA_S = 30


def pedir(url, clave, datos=None):
    """GET (o POST con `datos`) a la API de Adafruit IO; devuelve el JSON."""
    cuerpo = None
    cabeceras = {"X-AIO-Key": clave}
    if datos is not None:
        cuerpo = json.dumps(datos).encode("utf-8")
        cabeceras["Content-Type"] = "application/json"
    pedido = urllib.request.Request(url, data=cuerpo, headers=cabeceras)
    with urllib.request.urlopen(pedido, timeout=15) as respuesta:
        return json.loads(respuesta.read().decode("utf-8"))


def ultimo_dato(usuario, clave, feed):
    """(valor, ts) del último dato del feed, o (None, None) si está vacío."""
    datos = pedir(API.format(usuario=usuario, feed=feed) + "?limit=1", clave)
    if not datos:
        return None, None
    creado = datetime.fromisoformat(datos[0]["created_at"].replace("Z", "+00:00"))
    return datos[0]["value"], creado.timestamp()


def iguales(valor_aio, valor_db):
    """Adafruit guarda todo como texto: se comparan como número si se puede."""
    if valor_db is None:
        return valor_aio in (None, "", "None")
    try:
        return abs(float(valor_aio) - float(valor_db)) < 0.05
    except (TypeError, ValueError):
        return str(valor_aio) == str(valor_db)


def hora(ts):
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def revisar_feeds(con, usuario, clave):
    """Imprime una fila por feed; devuelve cuántos no coinciden."""
    fallas = 0
    for feed, columna in COLUMNAS.items():
        valor, ts = ultimo_dato(usuario, clave, feed)
        if ts is None:
            print("  ??  {:15} vacío en Adafruit".format(feed))
            fallas += 1
            continue
        filas = con.execute(
            "SELECT {} FROM lecturas WHERE reenviado = 0 AND ts_recibido BETWEEN ? AND ?"
            .format(columna), (ts - VENTANA_S, ts + 2)).fetchall()
        ok = any(iguales(valor, fila[0]) for fila in filas)
        if not filas:
            detalle = "sin lecturas en la base a esa hora"
        else:
            detalle = "base: " + ", ".join(sorted({str(f[0]) for f in filas}))
        print("  {}  {:15} {:>10} a las {}   {}".format(
            "OK" if ok else "XX", feed, valor, hora(ts), detalle))
        fallas += 0 if ok else 1

    valor, ts = ultimo_dato(usuario, clave, "eventos")
    if ts is None:
        print("  ??  eventos         vacío en Adafruit")
        return fallas + 1
    filas = con.execute(
        "SELECT tipo, bahia, reenviado, datos FROM eventos "
        "WHERE ts_recibido BETWEEN ? AND ?", (ts - 120, ts + 2)).fetchall()
    textos = []
    for tipo, bahia, reenviado, datos in filas:
        evento = json.loads(datos) if datos else {}
        evento.update(tipo=tipo, bahia=bahia, rep=reenviado)
        textos.append(texto_evento(evento))
    ok = valor in textos
    print("  {}  {:15} {!r} a las {}".format("OK" if ok else "XX", "eventos", valor, hora(ts)))
    return fallas + (0 if ok else 1)


def revisar_dashboard(usuario, clave):
    """Imprime los bloques mal configurados; devuelve cuántos problemas hay."""
    bloques = pedir("https://io.adafruit.com/api/v2/{}/dashboards/{}/blocks".format(
        usuario, DASHBOARD), clave)
    lista = problemas(bloques)
    for texto in lista:
        print("  XX  dashboard: " + texto)
    if not lista:
        print("  OK  dashboard: {} bloques enlazados a su feed".format(len(BLOQUES)))
    return len(lista)


def probar_comando(con, usuario, clave):
    """Publica solar_off en Adafruit y espera el ack del Pico. True si llegó ok."""
    inicio = time.time()
    pedir(API.format(usuario=usuario, feed="comandos"), clave, {"value": "solar_off"})
    print("  ->  comando solar_off publicado en Adafruit, esperando ack del Pico...")
    while time.time() - inicio < 30:
        fila = con.execute(
            "SELECT estado, ts_enviado, ts_ack FROM comandos WHERE origen = 'adafruit' "
            "AND ts_enviado >= ? ORDER BY id DESC LIMIT 1", (inicio - 1,)).fetchone()
        if fila and fila[0] != "enviado":
            ok = fila[0] == "ok"
            print("  {}  ack {} en {:.1f} s desde Adafruit".format(
                "OK" if ok else "XX", fila[0], fila[2] - inicio))
            return ok
        time.sleep(1)
    print("  XX  no llegó el ack en 30 s (¿está corriendo el Pico?)")
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--comando", action="store_true",
                        help="probar también un comando desde Adafruit hasta el Pico")
    args = parser.parse_args()

    usuario = os.environ.get("AIO_USUARIO", "")
    clave = os.environ.get("AIO_CLAVE", "")
    if not usuario or not clave:
        sys.exit("Faltan AIO_USUARIO / AIO_CLAVE (corre esto dentro del puente con internet).")
    ruta = os.environ.get("DB_RUTA", "datos/voltagrid.db")
    con = sqlite3.connect("file:{}?mode=ro".format(ruta), uri=True)

    print("Adafruit IO vs base local:")
    try:
        fallas = revisar_feeds(con, usuario, clave)
        fallas += revisar_dashboard(usuario, clave)
        if args.comando and not probar_comando(con, usuario, clave):
            fallas += 1
    except OSError as error:
        sys.exit("No se pudo consultar Adafruit IO: {}".format(error))
    print("Todo coincide." if fallas == 0 else "{} cosas no coinciden.".format(fallas))
    sys.exit(1 if fallas else 0)


if __name__ == "__main__":
    main()
