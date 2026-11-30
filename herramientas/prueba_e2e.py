"""Prueba de punta a punta con Docker: broker + puente + estación simulada.

Uso:
    python herramientas/prueba_e2e.py

Levanta un VoltaGrid aparte (proyecto `voltagrid-prueba`, web en 18080,
broker en 11883 y base en una carpeta temporal), así que no toca la
instancia que esté corriendo ni datos/voltagrid.db. Al terminar lo apaga.

Comprueba:
  1. La telemetría de la estación llega al panel.
  2. Un comando desde la web vuelve con ack ok.
  3. Un comando inválido se rechaza.
  4. Caída de red simulada (segundos 20 a 35): llegan red_caida y las lecturas
     guardadas con reenviado = 1, y red_restaurada.
  5. Al reiniciar el puente no se pierde nada, y el archivo de la base (visto
     desde fuera del contenedor) tiene las mismas lecturas que muestra la API.

Sale con código 1 si algo falla. Solo usa la biblioteca estándar.
"""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PROYECTO = "voltagrid-prueba"
WEB = "18080"
MQTT = "11883"
URL = "http://127.0.0.1:" + WEB
CORTE = (20, 35)

fallas = []


def compose(*args, check=True, entorno=None):
    comando = ["docker", "compose", "-p", PROYECTO,
               "-f", "compose.yml", "-f", "compose.offline.yml",
               "--profile", "simulador", *args]
    resultado = subprocess.run(comando, cwd=RAIZ, env=entorno, capture_output=True, text=True)
    if check and resultado.returncode != 0:
        print(resultado.stdout + resultado.stderr)
        raise SystemExit("docker compose {} falló".format(" ".join(args)))
    return resultado


def api(ruta, datos=None):
    """GET (o POST con `datos`) al panel; devuelve (código, json)."""
    cuerpo = json.dumps(datos).encode("utf-8") if datos is not None else None
    pedido = urllib.request.Request(URL + ruta, data=cuerpo,
                                    headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=5) as respuesta:
            return respuesta.status, json.loads(respuesta.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8") or "{}")


def esperar(descripcion, condicion, segundos):
    """Repite `condicion()` hasta que devuelva algo verdadero o se acabe el tiempo."""
    limite = time.time() + segundos
    while time.time() < limite:
        try:
            valor = condicion()
        except (OSError, ValueError):
            valor = None
        if valor:
            return valor
        time.sleep(1)
    fallas.append(descripcion)
    print("  FALLA  " + descripcion)
    return None


def bien(texto):
    print("  OK     " + texto)


def revisar(ok, texto):
    if ok:
        bien(texto)
    else:
        fallas.append(texto)
        print("  FALLA  " + texto)


def lecturas_api():
    return len(api("/api/historial?minutos=60")[1]["puntos"])


def main():
    datos = Path(tempfile.mkdtemp(prefix="voltagrid-prueba-"))
    entorno = dict(os.environ, VOLTAGRID_WEB=WEB, VOLTAGRID_MQTT=MQTT,
                   VOLTAGRID_DATOS=str(datos))
    print("Levantando VoltaGrid de prueba (web {}, broker {})...".format(WEB, MQTT))
    compose("down", "-v", "--remove-orphans", check=False, entorno=entorno)
    try:
        compose("up", "-d", "--build", "broker", "puente", entorno=entorno)
        esperar("el panel no respondió", lambda: api("/api/estado")[0] == 200, 60)
        compose("run", "-d", "--no-deps", "simulador", "python", "herramientas/simulador.py",
                "--host", "broker", "--port", "1883", "--sin-tls", "--usuario", "",
                "--corte", "{}:{}".format(*CORTE), entorno=entorno)
        inicio = time.time()
        probar(inicio)
        probar_reinicio(datos, entorno)
    finally:
        compose("down", "-v", "--remove-orphans", check=False, entorno=entorno)

    print()
    if fallas:
        print("{} pruebas fallaron.".format(len(fallas)))
        sys.exit(1)
    print("Todas las pruebas pasaron.")


def probar(inicio):
    estado = esperar("no llegó telemetría de la estación",
                     lambda: api("/api/estado")[1]["telemetria"], 30)
    if estado:
        bien("telemetría llegando (estado {}, boot {})".format(estado["est"], estado["boot"]))

    codigo, respuesta = api("/api/comando", {"cmd": "limite", "valor": 15})
    revisar(codigo == 202, "comando limite 15 aceptado por la web ({})".format(codigo))
    cmd_id = respuesta.get("id")

    def ack():
        for comando in api("/api/comandos")[1]["comandos"]:
            if comando["cmd_id"] == cmd_id and comando["estado"] != "enviado":
                return comando
        return None

    comando = esperar("no llegó el ack del comando", ack, 15)
    if comando:
        revisar(comando["estado"] == "ok", "ack {} en {:.1f} s".format(
            comando["estado"], comando["ts_ack"] - comando["ts_enviado"]))
    estado = esperar("el límite no cambió a 15 kW",
                     lambda: api("/api/estado")[1]["telemetria"]["lim"] == 15, 15)
    if estado:
        bien("la estación aplicó el límite de 15 kW")

    codigo, _ = api("/api/comando", {"cmd": "borrar_todo"})
    revisar(codigo == 400, "comando inválido rechazado ({})".format(codigo))

    espera = inicio + CORTE[1] + 15 - time.time()
    if espera > 0:
        print("  ...    esperando la caída de red simulada ({:.0f} s)".format(espera))
        time.sleep(espera)
    eventos = api("/api/eventos?limite=50")[1]["eventos"]
    tipos = {(e["tipo"], e["reenviado"]) for e in eventos}
    revisar(("red_caida", 1) in tipos, "evento red_caida reenviado al volver la red")
    revisar(("red_restaurada", 0) in tipos, "evento red_restaurada")
    reenviadas = [p for p in api("/api/historial?minutos=60")[1]["puntos"] if p["reenviado"]]
    revisar(len(reenviadas) >= 1,
            "{} lecturas guardadas durante la caída llegaron con reenviado = 1".format(
                len(reenviadas)))


def probar_reinicio(datos, entorno):
    antes = lecturas_api()
    compose("restart", "puente", entorno=entorno)
    esperar("el panel no volvió después de reiniciar",
            lambda: api("/api/estado")[0] == 200, 30)
    despues = lecturas_api()
    revisar(despues >= antes, "reinicio del puente: {} lecturas antes, {} después".format(
        antes, despues))

    con = sqlite3.connect("file:{}?mode=ro".format(datos / "voltagrid.db"), uri=True)
    en_archivo = con.execute("SELECT COUNT(*) FROM lecturas").fetchone()[0]
    con.close()
    en_api = lecturas_api()
    revisar(abs(en_archivo - en_api) <= 2,
            "el archivo de la base tiene las lecturas ({} en archivo, {} en la API)".format(
                en_archivo, en_api))


if __name__ == "__main__":
    main()
