"""Pruebas de la validación de mensajes del contrato VoltaGrid."""

from backend import validacion


def telemetria_valida(**cambios):
    """Telemetría completa y válida según la sección 5 del contrato."""
    d = {
        "boot": "a1b2c3d4", "seq": 42, "ts": 1764450000, "sync": 1, "rep": 0,
        "sol": 6.8, "edif": 3.2, "lim": 11.0, "disp": 14.6, "total": 11.1,
        "temp": 31.5, "hum": 40.0, "est": "LIMITADO", "modo": "normal",
        "A": {"on": 1, "soc": 45.2, "kw": 7.4, "st": "CARGANDO", "kwh": 3.10, "kws": 2.05},
        "B": {"on": 1, "soc": 80.1, "kw": 3.7, "st": "CARGANDO", "kwh": 9.80, "kws": 4.40},
    }
    d.update(cambios)
    return d


def evento_valido(**cambios):
    """Evento completo y válido según la sección 5 del contrato."""
    d = {"boot": "a1b2c3d4", "seq": 7, "ts": 1764450000, "sync": 1, "rep": 0,
         "tipo": "conectado", "bahia": "A"}
    d.update(cambios)
    return d


def test_telemetria_valida():
    ok, error = validacion.validar_telemetria(telemetria_valida())
    assert ok is True
    assert error is None


def test_telemetria_sin_sol_falla():
    d = telemetria_valida()
    del d["sol"]
    ok, error = validacion.validar_telemetria(d)
    assert ok is False
    assert "sol" in error


def test_telemetria_est_invalido():
    ok, error = validacion.validar_telemetria(telemetria_valida(est="ROTO"))
    assert ok is False
    assert "est" in error


def test_telemetria_seq_bool_falla():
    ok, _ = validacion.validar_telemetria(telemetria_valida(seq=True))
    assert ok is False


def test_telemetria_sin_kwh_pasa():
    d = telemetria_valida()
    del d["A"]["kwh"]
    del d["A"]["kws"]
    ok, error = validacion.validar_telemetria(d)
    assert ok is True
    assert error is None


def test_evento_valido():
    ok, error = validacion.validar_evento(evento_valido())
    assert ok is True
    assert error is None


def test_evento_tipo_desconocido_falla():
    ok, error = validacion.validar_evento(evento_valido(tipo="explosion"))
    assert ok is False
    assert "tipo" in error


def test_evento_bahia_c_falla():
    ok, error = validacion.validar_evento(evento_valido(bahia="C"))
    assert ok is False
    assert "bahia" in error


def test_ack_valido():
    ok, error = validacion.validar_ack(
        {"id": "c-1764450000-7", "ok": True, "detalle": "Bahía A pausada", "ts": 1764450001})
    assert ok is True
    assert error is None


def test_ack_sin_id_falla():
    ok, error = validacion.validar_ack({"ok": True, "detalle": "x"})
    assert ok is False
    assert "id" in error


def test_ts_efectivo_sin_sync_usa_recibido():
    assert validacion.ts_efectivo({"sync": 0, "ts": 1764450000}, 1000.0) == 1000.0


def test_ts_efectivo_con_sync_usa_el_del_pico():
    assert validacion.ts_efectivo({"sync": 1, "ts": 1764450000}, 1000.0) == 1764450000


def test_ts_efectivo_con_ts_viejo_usa_recibido():
    assert validacion.ts_efectivo({"sync": 1, "ts": 5}, 1000.0) == 1000.0
