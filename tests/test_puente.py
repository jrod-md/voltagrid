"""Pruebas del puente MQTT."""

import json
from types import SimpleNamespace

from backend.db import BaseDatos
from backend.puente import Puente

TELEMETRIA = {
    "boot": "a1b2c3d4", "seq": 1, "ts": 1764450000, "sync": 1, "rep": 0,
    "sol": 6.8, "edif": 3.2, "lim": 11.0, "disp": 14.6, "total": 11.1,
    "temp": 31.5, "hum": 40.0, "est": "LIMITADO", "modo": "normal",
    "A": {"on": 1, "soc": 45.2, "kw": 7.4, "st": "CARGANDO", "kwh": 3.10, "kws": 2.05},
    "B": {"on": 1, "soc": 80.1, "kw": 3.7, "st": "CARGANDO", "kwh": 9.80, "kws": 4.40},
}


class DifusorFalso:
    def __init__(self):
        self.mensajes = []

    def publicar(self, tipo, datos):
        self.mensajes.append((tipo, datos))


class ColaFalsa:
    def __init__(self):
        self.telemetrias = []
        self.eventos = []

    def telemetria(self, d):
        self.telemetrias.append(d)

    def evento(self, texto):
        self.eventos.append(texto)


class PublicadorFalso:
    def __init__(self):
        self.publicados = []

    def __call__(self, topic, payload, qos):
        self.publicados.append((topic, payload, qos))


def _puente():
    db = BaseDatos(":memory:")
    difusor = DifusorFalso()
    cola = ColaFalsa()
    publicador = PublicadorFalso()
    config = SimpleNamespace(prefijo_base="voltagrid", dispositivo="est-01")
    puente = Puente(config, db, difusor, cola, publicador, lambda: 1000.0)
    return puente, db, difusor, cola, publicador


def test_telemetria_valida():
    puente, db, difusor, cola, _ = _puente()
    puente.procesar("voltagrid/est-01/telemetria", json.dumps(TELEMETRIA).encode())
    assert db.contar()["lecturas"] == 1
    assert puente.ultimo["telemetria"] == TELEMETRIA
    assert puente.ultimo["actualizado"] == 1000.0
    assert difusor.mensajes == [("telemetria", TELEMETRIA)]
    assert cola.telemetrias == [TELEMETRIA]


def test_telemetria_duplicada():
    puente, db, difusor, cola, _ = _puente()
    payload = json.dumps(TELEMETRIA).encode()
    puente.procesar("voltagrid/est-01/telemetria", payload)
    puente.procesar("voltagrid/est-01/telemetria", payload)
    assert db.contar()["lecturas"] == 1
    assert len(difusor.mensajes) == 1
    assert len(cola.telemetrias) == 1


def test_telemetria_reenviada():
    puente, db, difusor, cola, _ = _puente()
    datos = dict(TELEMETRIA, rep=1)
    puente.procesar("voltagrid/est-01/telemetria", json.dumps(datos).encode())
    assert db.contar()["lecturas"] == 1
    assert puente.ultimo["telemetria"] is None
    assert difusor.mensajes == [("reenviado", datos)]
    assert cola.telemetrias == []


def test_telemetria_invalida():
    puente, db, difusor, cola, _ = _puente()
    puente.procesar("voltagrid/est-01/telemetria", b'{"boot": "x"}')
    assert db.contar()["lecturas"] == 0
    assert difusor.mensajes == []
    assert cola.telemetrias == []


def test_evento_desconectado():
    puente, db, difusor, cola, _ = _puente()
    evento = {"boot": "a1b2c3d4", "seq": 5, "ts": 1764450000, "sync": 1, "rep": 0,
              "tipo": "desconectado", "bahia": "A", "soc_ini": 20, "soc_fin": 80,
              "kwh": 3.1, "kwh_solar": 2.0, "min": 30}
    puente.procesar("voltagrid/est-01/eventos", json.dumps(evento).encode())
    assert db.contar()["eventos"] == 1
    assert db.contar()["sesiones"] == 1
    tipo, datos = difusor.mensajes[0]
    assert tipo == "evento"
    assert datos["texto"] == "Bahía A liberada: 3.1 kWh (2.0 solar)"
    assert cola.eventos == ["Bahía A liberada: 3.1 kWh (2.0 solar)"]


def test_estado_online_false():
    puente, _, difusor, _, _ = _puente()
    puente.procesar("voltagrid/est-01/estado", json.dumps({"online": False}).encode())
    assert puente.ultimo["online"] is False
    assert difusor.mensajes == [("estado", {"online": False})]


def test_ack():
    puente, db, difusor, _, _ = _puente()
    cmd_id = puente.enviar_comando({"cmd": "pausar", "bahia": "A"}, "web")
    ack = {"id": cmd_id, "ok": True, "detalle": "Bahía A pausada", "ts": 1764450001}
    puente.procesar("voltagrid/est-01/cmd/ack", json.dumps(ack).encode())
    fila = db.comandos()[0]
    assert fila["estado"] == "ok"
    assert fila["detalle"] == "Bahía A pausada"
    assert fila["ts_ack"] >= fila["ts_enviado"]
    assert difusor.mensajes[-1] == ("ack", ack)


def test_json_roto_no_lanza():
    puente, _, difusor, _, _ = _puente()
    puente.procesar("voltagrid/est-01/telemetria", b"{no json")
    puente.procesar("voltagrid/est-01/eventos", b"[]")
    assert difusor.mensajes == []


def test_enviar_comando():
    puente, db, difusor, _, publicador = _puente()
    cmd_id = puente.enviar_comando({"cmd": "limite", "valor": 9.5}, "web")
    assert cmd_id.startswith("c-1000-")
    topic, payload, qos = publicador.publicados[0]
    assert topic == "voltagrid/est-01/cmd"
    assert qos == 1
    datos = json.loads(payload)
    assert datos["id"] == cmd_id
    assert datos["cmd"] == "limite"
    assert datos["valor"] == 9.5
    filas = db.comandos()
    assert len(filas) == 1
    assert filas[0]["cmd_id"] == cmd_id
    assert filas[0]["comando"] == "limite"
    assert filas[0]["parametros"] == {"valor": 9.5}
    assert difusor.mensajes[-1] == (
        "comando", {"id": cmd_id, "origen": "web", "cmd": "limite", "valor": 9.5})
