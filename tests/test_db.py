"""Pruebas de la capa de datos (SQLite) del puente VoltaGrid."""

import time

import pytest

from backend.db import BaseDatos


def telemetria(seq=1, ts=None, **cambios):
    """Telemetría completa y válida del contrato, lista para guardar."""
    d = {
        "boot": "a1b2c3d4", "seq": seq, "ts": time.time() if ts is None else ts,
        "sync": 1, "rep": 0,
        "sol": 6.8, "edif": 3.2, "lim": 11.0, "disp": 14.6, "total": 11.1,
        "temp": 31.5, "hum": 40.0, "est": "NORMAL", "modo": "normal",
        "A": {"on": 1, "soc": 45.2, "kw": 7.4, "st": "CARGANDO", "kwh": 3.10, "kws": 2.05},
        "B": {"on": 0, "soc": 0.0, "kw": 0.0, "st": "LIBRE", "kwh": 0.0, "kws": 0.0},
    }
    d.update(cambios)
    return d


def evento_desconectado(seq=1, ts=None, **cambios):
    """Evento `desconectado` con el resumen de la sesión."""
    d = {"boot": "b1b2c3d4", "seq": seq, "ts": time.time() if ts is None else ts,
         "sync": 1, "rep": 0, "tipo": "desconectado", "bahia": "A",
         "soc_ini": 20.0, "soc_fin": 55.0, "kwh": 12.5, "kwh_solar": 8.0, "min": 30}
    d.update(cambios)
    return d


def test_guardar_lectura_y_duplicado():
    bd = BaseDatos(":memory:")
    d = telemetria(seq=1)
    assert bd.guardar_lectura("est-01", d, d["ts"]) is True
    assert bd.guardar_lectura("est-01", d, d["ts"]) is False
    assert bd.contar()["lecturas"] == 1
    bd.cerrar()


def test_evento_desconectado_crea_sesion():
    bd = BaseDatos(":memory:")
    ev = evento_desconectado(seq=5)
    assert bd.guardar_evento("est-01", ev, ev["ts"]) is True
    ses = bd.sesiones()
    assert len(ses) == 1
    assert ses[0]["bahia"] == "A"
    assert ses[0]["kwh"] == 12.5
    assert ses[0]["kwh_solar"] == 8.0
    assert ses[0]["minutos"] == 30
    bd.cerrar()


def test_energia_hoy_ignora_la_de_hace_dos_dias():
    bd = BaseDatos(":memory:")
    ahora = time.time()
    hoy = evento_desconectado(seq=1, ts=ahora, kwh=10.0, kwh_solar=6.0)
    viejo = evento_desconectado(seq=2, ts=ahora - 2 * 86400, kwh=99.0, kwh_solar=99.0)
    bd.guardar_evento("est-01", hoy, hoy["ts"])
    bd.guardar_evento("est-01", viejo, viejo["ts"])
    energia = bd.energia_hoy(ahora)
    assert energia["kwh"] == 10.0
    assert energia["kwh_solar"] == 6.0
    assert energia["sesiones"] == 1
    bd.cerrar()


def test_historial_filtra_y_respeta_max_puntos():
    bd = BaseDatos(":memory:")
    ahora = time.time()
    for i in range(1000):
        d = telemetria(seq=i, ts=ahora - 1000 + i)
        bd.guardar_lectura("est-01", d, d["ts"])
    fuera = telemetria(seq=9999, ts=ahora - 7200)
    bd.guardar_lectura("est-01", fuera, fuera["ts"])

    datos = bd.historial(minutos=60, max_puntos=300, ahora=ahora)
    assert len(datos) <= 300
    assert datos[-1]["ts"] == pytest.approx(ahora - 1)
    assert all(x["ts"] >= ahora - 3600 for x in datos)
    bd.cerrar()


def test_eventos_devuelve_datos_como_dict():
    bd = BaseDatos(":memory:")
    ev = {"boot": "b1", "seq": 1, "ts": time.time(), "sync": 1, "rep": 0,
          "tipo": "red_restaurada", "pendientes": 12}
    bd.guardar_evento("est-01", ev, ev["ts"])
    eventos = bd.eventos()
    assert eventos[0]["tipo"] == "red_restaurada"
    assert eventos[0]["datos"] == {"pendientes": 12}
    bd.cerrar()


def test_registrar_comando_y_actualizar_ack():
    bd = BaseDatos(":memory:")
    bd.registrar_comando("c-1", "est-01", "web", "pausar", {"bahia": "A"}, time.time())
    assert bd.comandos()[0]["estado"] == "enviado"
    assert bd.actualizar_ack("c-1", True, "Bahía A pausada", time.time()) is True
    comando = bd.comandos()[0]
    assert comando["estado"] == "ok"
    assert comando["detalle"] == "Bahía A pausada"
    assert comando["parametros"] == {"bahia": "A"}
    bd.cerrar()


def test_actualizar_ack_inexistente_devuelve_false():
    bd = BaseDatos(":memory:")
    assert bd.actualizar_ack("c-inexistente", True, "x", time.time()) is False
    bd.cerrar()


def test_contar():
    bd = BaseDatos(":memory:")
    d = telemetria(seq=1)
    bd.guardar_lectura("est-01", d, d["ts"])
    conteo = bd.contar()
    assert conteo == {"lecturas": 1, "eventos": 0, "comandos": 0, "sesiones": 0}
    bd.cerrar()


def test_crea_carpeta_padre(tmp_path):
    ruta = tmp_path / "datos" / "voltagrid.db"
    bd = BaseDatos(ruta)
    d = telemetria(seq=1)
    assert bd.guardar_lectura("est-01", d, d["ts"]) is True
    bd.cerrar()
    assert ruta.exists()
