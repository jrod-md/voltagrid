"""Pruebas del servidor HTTP del puente."""

import http.client
import json
import threading
from types import SimpleNamespace

import pytest

from backend.api import Difusor, crear_servidor
from backend.db import BaseDatos

TELEMETRIA = {
    "boot": "a1b2c3d4", "seq": 1, "ts": 1764450000, "sync": 1, "rep": 0,
    "sol": 6.8, "edif": 3.2, "lim": 11.0, "disp": 14.6, "total": 11.1,
    "temp": 31.5, "hum": 40.0, "est": "LIMITADO", "modo": "normal",
    "A": {"on": 1, "soc": 45.2, "kw": 7.4, "st": "CARGANDO", "kwh": 3.10, "kws": 2.05},
    "B": {"on": 1, "soc": 80.1, "kw": 3.7, "st": "CARGANDO", "kwh": 9.80, "kws": 4.40},
}


class AppFalsa:
    """Doble de prueba con la interfaz que espera el servidor."""

    def __init__(self):
        self.db = BaseDatos(":memory:")
        self.difusor = Difusor()
        self.ultimo = {"telemetria": TELEMETRIA, "online": True, "actualizado": 1764450000}
        self.config = SimpleNamespace(factor_co2=0.4, tarifa=0.2)
        self.comandos = []

    def enviar_comando(self, cmd, origen):
        self.comandos.append((cmd, origen))
        return "c-1"


@pytest.fixture
def servidor(tmp_path):
    (tmp_path / "index.html").write_text("<h1>VoltaGrid</h1>", encoding="utf-8")
    app = AppFalsa()
    srv = crear_servidor(app, "127.0.0.1", 0, web_dir=tmp_path)
    hilo = threading.Thread(target=srv.serve_forever, daemon=True)
    hilo.start()
    yield app, srv, srv.server_address[1]
    srv.shutdown()
    srv.server_close()
    app.db.cerrar()


def _get(puerto, ruta):
    con = http.client.HTTPConnection("127.0.0.1", puerto, timeout=5)
    con.request("GET", ruta)
    resp = con.getresponse()
    cuerpo = resp.read()
    con.close()
    return resp.status, cuerpo


def _post(puerto, ruta, cuerpo):
    con = http.client.HTTPConnection("127.0.0.1", puerto, timeout=5)
    con.request("POST", ruta, body=cuerpo, headers={"Content-Type": "application/json"})
    resp = con.getresponse()
    datos = resp.read()
    con.close()
    return resp.status, datos


def test_index(servidor):
    _, _, puerto = servidor
    estado, cuerpo = _get(puerto, "/")
    assert estado == 200
    assert b"VoltaGrid" in cuerpo


def test_estado(servidor):
    _, _, puerto = servidor
    estado, cuerpo = _get(puerto, "/api/estado")
    assert estado == 200
    datos = json.loads(cuerpo)
    assert datos["online"] is True
    assert datos["telemetria"]["sol"] == 6.8


def test_resumen(servidor):
    _, _, puerto = servidor
    estado, cuerpo = _get(puerto, "/api/resumen")
    assert estado == 200
    datos = json.loads(cuerpo)
    assert datos["kwh"] == round(3.10 + 9.80, 2)
    assert datos["kwh_solar"] == round(2.05 + 4.40, 2)
    assert datos["sesiones"] == 0


def test_comando_valido(servidor):
    app, _, puerto = servidor
    cuerpo = json.dumps({"cmd": "pausar", "bahia": "A"}).encode("utf-8")
    estado, datos = _post(puerto, "/api/comando", cuerpo)
    assert estado == 202
    assert json.loads(datos)["id"] == "c-1"
    assert app.comandos == [{"cmd": "pausar", "bahia": "A"}]
    assert app.comandos[0][1] == "web"


def test_comando_invalido(servidor):
    app, _, puerto = servidor
    cuerpo = json.dumps({"cmd": "pausar", "bahia": "Z"}).encode("utf-8")
    estado, _ = _post(puerto, "/api/comando", cuerpo)
    assert estado == 400
    assert app.comandos == []


def test_comando_json_roto(servidor):
    _, _, puerto = servidor
    estado, _ = _post(puerto, "/api/comando", b"{no json")
    assert estado == 400


def test_path_traversal(servidor):
    _, _, puerto = servidor
    for ruta in ("/api/../backend/db.py", "/..%2Fbackend%2Fdb.py"):
        estado, _ = _get(puerto, ruta)
        assert estado == 404


def test_api_desconocida(servidor):
    _, _, puerto = servidor
    estado, _ = _get(puerto, "/api/nada")
    assert estado == 404


def _leer_hasta(resp, marca, limite=8192):
    datos = b""
    while marca not in datos and len(datos) < limite:
        trozo = resp.read(1)
        if not trozo:
            break
        datos += trozo
    return datos


def test_stream(servidor):
    app, _, puerto = servidor
    con = http.client.HTTPConnection("127.0.0.1", puerto, timeout=5)
    con.request("GET", "/api/stream")
    resp = con.getresponse()
    assert resp.status == 200
    assert resp.getheader("Content-Type") == "text/event-stream"
    assert b"event: hola" in _leer_hasta(resp, b"event: hola")
    app.difusor.publicar("telemetria", {"x": 1})
    assert b"event: telemetria" in _leer_hasta(resp, b"event: telemetria")
    con.close()
