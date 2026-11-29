import json
import os

from buffer import Buffer


def _ruta(tmp_path):
    return str(tmp_path / "buffer.jsonl")


def _leer(ruta):
    datos = []
    with open(ruta, "r") as f:
        for linea in f:
            if linea.strip():
                datos.append(json.loads(linea))
    return datos


def test_guardar_y_persistencia(tmp_path):
    ruta = _ruta(tmp_path)
    b = Buffer(ruta)
    b.guardar("telemetria", {"n": 1})
    b.guardar("eventos", {"n": 2})
    b.guardar("telemetria", {"n": 3})
    assert b.pendientes() == 3
    # Un Buffer nuevo sobre el mismo archivo tambien cuenta 3.
    assert Buffer(ruta).pendientes() == 3


def test_recorte_deja_las_ultimas(tmp_path):
    ruta = _ruta(tmp_path)
    b = Buffer(ruta, maximo=5)
    for i in range(8):
        b.guardar("telemetria", {"n": i})
    assert b.pendientes() == 5
    datos = _leer(ruta)
    assert [d["p"]["n"] for d in datos] == [3, 4, 5, 6, 7]


def test_reenviar_todo(tmp_path):
    ruta = _ruta(tmp_path)
    b = Buffer(ruta)
    for i in range(3):
        b.guardar("telemetria", {"n": i, "ts": 100 + i})
    recibidos = []

    def publicar(tipo, payload):
        recibidos.append((tipo, payload))
        return True

    assert b.reenviar(publicar, lote=20) == 3
    assert b.pendientes() == 0
    assert not os.path.exists(ruta)
    assert len(recibidos) == 3
    for i in range(3):
        tipo, payload = recibidos[i]
        assert tipo == "telemetria"
        assert payload["rep"] == 1
        assert payload["ts"] == 100 + i


def test_reenviar_por_lotes(tmp_path):
    ruta = _ruta(tmp_path)
    b = Buffer(ruta)
    for i in range(5):
        b.guardar("telemetria", {"n": i})
    enviados = []

    def publicar(tipo, payload):
        enviados.append(payload["n"])
        return True

    assert b.reenviar(publicar, lote=2) == 2
    assert b.pendientes() == 3
    assert enviados == [0, 1]
    datos = _leer(ruta)
    assert [d["p"]["n"] for d in datos] == [2, 3, 4]
    assert not os.path.exists(ruta + ".tmp")


def test_reenviar_se_detiene_al_fallar(tmp_path):
    ruta = _ruta(tmp_path)
    b = Buffer(ruta)
    for i in range(4):
        b.guardar("telemetria", {"n": i})
    llamadas = []

    def publicar(tipo, payload):
        llamadas.append(payload["n"])
        return len(llamadas) != 2

    assert b.reenviar(publicar, lote=20) == 1
    assert b.pendientes() == 3
    datos = _leer(ruta)
    assert [d["p"]["n"] for d in datos] == [1, 2, 3]


def test_reenviar_con_excepcion(tmp_path):
    ruta = _ruta(tmp_path)
    b = Buffer(ruta)
    for i in range(3):
        b.guardar("telemetria", {"n": i})

    def publicar(tipo, payload):
        raise RuntimeError("sin red")

    assert b.reenviar(publicar, lote=20) == 0
    assert b.pendientes() == 3
    datos = _leer(ruta)
    assert [d["p"]["n"] for d in datos] == [0, 1, 2]


def test_linea_corrupta_se_descarta(tmp_path):
    ruta = _ruta(tmp_path)
    b = Buffer(ruta)
    b.guardar("telemetria", {"n": 0})
    with open(ruta, "a") as f:
        f.write("esto no es json\n")
    b.guardar("telemetria", {"n": 1})
    b.guardar("telemetria", {"n": 2})
    enviados = []

    def publicar(tipo, payload):
        enviados.append(payload["n"])
        return True

    assert b.reenviar(publicar, lote=20) == 3
    assert enviados == [0, 1, 2]
    assert b.pendientes() == 0
    assert not os.path.exists(ruta)


def test_reenviar_sin_archivo(tmp_path):
    ruta = _ruta(tmp_path)
    b = Buffer(ruta)
    assert b.pendientes() == 0
    assert b.reenviar(lambda tipo, payload: True) == 0


def test_no_queda_tmp(tmp_path):
    ruta = _ruta(tmp_path)
    b = Buffer(ruta, maximo=3)
    for i in range(6):
        b.guardar("telemetria", {"n": i})
    assert not os.path.exists(ruta + ".tmp")
    assert b.reenviar(lambda tipo, payload: True, lote=20) == 3
    assert not os.path.exists(ruta + ".tmp")
    assert not os.path.exists(ruta)
