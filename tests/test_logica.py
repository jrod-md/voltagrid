"""Pruebas de la lógica pura de la estación (wokwi/logica.py)."""

import logica


def _estacion():
    """Estación con soc inicial fijo en 15.0 %."""
    return logica.Estacion(aleatorio=lambda: 0.0)


def test_disponible_normal():
    assert logica.disponible_kw(2.0, 3.0, 11.0, "normal") == 10.0


def test_disponible_edificio_alto():
    assert logica.disponible_kw(0.0, 20.0, 11.0, "normal") == 0.0


def test_disponible_solar():
    assert logica.disponible_kw(2.0, 3.0, 11.0, "solar") == 2.0


def test_acepta_kw():
    assert logica.acepta_kw(50) == logica.CARGADOR_MAX_KW
    assert abs(logica.acepta_kw(90) - 3.7) < 1e-9
    assert logica.acepta_kw(99) == logica.CARGA_MIN_KW
    assert logica.acepta_kw(100) == 0.0


def test_tope_bahia_calor():
    assert logica.tope_bahia(50, 46.0) == 3.7


def test_repartir_dos_lleno():
    r = logica.repartir(14.8, [("A", 1, 7.4), ("B", 2, 7.4)])
    assert r["A"] == 7.4
    assert r["B"] == 7.4


def test_repartir_diez():
    r = logica.repartir(10.0, [("A", 1, 7.4), ("B", 2, 7.4)])
    assert r["A"] == 5.0
    assert r["B"] == 5.0


def test_repartir_poco():
    r = logica.repartir(2.0, [("A", 1, 7.4), ("B", 2, 7.4)])
    assert r["A"] == 2.0
    assert r["B"] == 0.0


def test_repartir_topes():
    r = logica.repartir(10.0, [("A", 1, 3.7), ("B", 2, 7.4)])
    assert r["A"] == 3.7
    assert r["B"] == 6.3


def test_repartir_vacio():
    assert logica.repartir(10.0, []) == {}


def test_repartir_no_excede():
    for disp in (0.0, 1.0, 2.0, 5.0, 7.4, 10.0, 14.8, 20.0):
        r = logica.repartir(disp, [("A", 1, 7.4), ("B", 2, 7.4), ("C", 3, 3.7)])
        total = 0.0
        for nombre in r:
            total += r[nombre]
        assert total <= disp + 1e-9


def test_conectar_a():
    est = _estacion()
    eventos = est.alternar_bahia("A")
    assert eventos[0]["tipo"] == "conectado"
    assert eventos[0]["bahia"] == "A"
    assert eventos[0]["soc_ini"] == 15.0
    assert est.bahias["A"].conectado is True
    assert est.bahias["A"].soc == 15.0


def test_bahia_invalida():
    est = _estacion()
    assert est.alternar_bahia("C") == []


def test_paso_carga_normal():
    est = _estacion()
    est.alternar_bahia("A")
    est.paso(6.0, 0.0, 25.0, 50.0, 1)
    assert est.disp == 17.0
    assert est.bahias["A"].kw == 7.4
    assert est.bahias["A"].estado == "CARGANDO"
    assert est.total == 7.4
    assert est.estado == "NORMAL"


def test_paso_limitado():
    est = _estacion()
    est.alternar_bahia("A")
    est.alternar_bahia("B")
    est.paso(0.0, 1.0, 25.0, 50.0, 1)
    assert est.disp == 10.0
    assert est.bahias["A"].kw == 5.0
    assert est.bahias["B"].kw == 5.0
    assert est.estado == "LIMITADO"


def test_soc_sube():
    est = _estacion()
    est.alternar_bahia("A")
    est.paso(6.0, 0.0, 25.0, 50.0, 1)
    esperado = 15.0 + 7.4 * 120 / 3600 / 60 * 100
    assert abs(est.bahias["A"].soc - esperado) < 0.01


def test_desconectar_resumen():
    est = _estacion()
    est.alternar_bahia("A")
    est.paso(6.0, 0.0, 25.0, 50.0, 1)
    eventos = est.alternar_bahia("A")
    assert eventos[0]["tipo"] == "desconectado"
    assert eventos[0]["kwh"] > 0
    assert eventos[0]["kwh_solar"] <= eventos[0]["kwh"]
    assert est.bahias["A"].conectado is False
    assert est.bahias["A"].kw == 0.0


def test_boton_rojo_sostenido_libera_en_la_segunda_pulsacion():
    est = logica.Estacion(lambda: 0.5)
    assert est.pulsar_paro() == [{"tipo": "emergencia"}]
    assert est.sostener_paro() == []  # la misma pulsación que paró no libera
    assert est.emergencia is True
    assert est.pulsar_paro() == []
    assert est.sostener_paro() == [{"tipo": "emergencia_liberada"}]
    assert est.emergencia is False
    assert est.sostener_paro() == []


def test_reset_desarma_el_boton_rojo():
    est = logica.Estacion(lambda: 0.5)
    est.pulsar_paro()
    est.pulsar_paro()
    est.aplicar_comando({"cmd": "reset"})
    est.activar_emergencia()
    assert est.sostener_paro() == []
    assert est.emergencia is True


def test_emergencia():
    est = _estacion()
    est.alternar_bahia("A")
    est.paso(6.0, 0.0, 25.0, 50.0, 1)
    eventos = est.activar_emergencia()
    assert eventos == [{"tipo": "emergencia"}]
    assert est.activar_emergencia() == []
    est.paso(6.0, 0.0, 25.0, 50.0, 1)
    assert est.bahias["A"].kw == 0.0
    assert est.bahias["A"].estado == "DETENIDA"
    assert est.estado == "EMERGENCIA"
    assert est.total == 0.0
    assert est.color_rgb() == (1, 0, 0, True)
    assert est.patron_buzzer() == "sirena"
    ok, detalle, eventos = est.aplicar_comando({"cmd": "reset"})
    assert ok is True
    assert detalle == "Emergencia liberada"
    assert eventos[0]["tipo"] == "emergencia_liberada"
    assert est.emergencia is False


def test_falla_histeresis():
    est = _estacion()
    est.alternar_bahia("A")
    eventos = est.paso(6.0, 0.0, 61.0, 50.0, 1)
    tipos = []
    for evento in eventos:
        tipos.append(evento["tipo"])
    assert "falla" in tipos
    assert est.estado == "FALLA"
    assert est.bahias["A"].estado == "DETENIDA"
    assert est.bahias["A"].kw == 0.0
    assert est.patron_buzzer() == "pitidos"
    est.paso(6.0, 0.0, 55.0, 50.0, 1)
    assert est.falla is True
    assert est.estado == "FALLA"
    eventos = est.paso(6.0, 0.0, 49.0, 50.0, 1)
    tipos = []
    for evento in eventos:
        tipos.append(evento["tipo"])
    assert "falla_liberada" in tipos
    assert est.falla is False


def test_temp_none_conserva():
    est = _estacion()
    est.paso(6.0, 0.0, 30.0, 50.0, 1)
    est.paso(6.0, 0.0, None, 50.0, 1)
    assert est.temp == 30.0


def test_comando_pausar():
    est = _estacion()
    est.alternar_bahia("A")
    est.paso(6.0, 0.0, 25.0, 50.0, 1)
    ok, detalle, eventos = est.aplicar_comando({"cmd": "pausar", "bahia": "A"})
    assert ok is True
    assert detalle == "Bahía A pausada"
    assert est.bahias["A"].pausada is True
    assert eventos[-1] == {"tipo": "comando", "cmd": "pausar", "ok": True}
    est.paso(6.0, 0.0, 25.0, 50.0, 1)
    assert est.bahias["A"].kw == 0.0
    assert est.bahias["A"].estado == "PAUSADA"
    ok, detalle, eventos = est.aplicar_comando({"cmd": "reanudar", "bahia": "A"})
    assert ok is True
    assert detalle == "Bahía A reanudada"
    assert est.bahias["A"].pausada is False


def test_comando_bahia_invalida():
    est = _estacion()
    ok, detalle, eventos = est.aplicar_comando({"cmd": "pausar", "bahia": "C"})
    assert ok is False
    assert detalle == "Bahía inválida"
    assert eventos[-1]["tipo"] == "comando"


def test_comando_limite():
    est = _estacion()
    ok, detalle, eventos = est.aplicar_comando({"cmd": "limite", "valor": 2})
    assert ok is False
    assert detalle == "Límite fuera de rango (3-22 kW)"
    ok, detalle, eventos = est.aplicar_comando({"cmd": "limite", "valor": 9})
    assert ok is True
    assert est.limite == 9.0
    assert detalle == "Límite de red 9.0 kW"
    ok, detalle, eventos = est.aplicar_comando({"cmd": "limite", "valor": True})
    assert ok is False
    assert detalle == "Límite fuera de rango (3-22 kW)"


def test_comando_modo():
    est = _estacion()
    ok, detalle, eventos = est.aplicar_comando({"cmd": "modo", "valor": "solar"})
    assert ok is True
    assert detalle == "Modo solar"
    assert est.modo == "solar"
    est.alternar_bahia("A")
    est.paso(6.0, 3.0, 25.0, 50.0, 1)
    assert est.disp == 6.0
    ok, detalle, eventos = est.aplicar_comando({"cmd": "modo", "valor": "normal"})
    assert ok is True
    assert detalle == "Modo normal"
    ok, detalle, eventos = est.aplicar_comando({"cmd": "modo", "valor": "otro"})
    assert ok is False
    assert detalle == "Modo inválido"


def test_comando_desconocido():
    est = _estacion()
    ok, detalle, eventos = est.aplicar_comando({"cmd": "xyz"})
    assert ok is False
    assert detalle == "Comando desconocido"
    assert eventos[-1] == {"tipo": "comando", "cmd": "xyz", "ok": False}
    ok, detalle, eventos = est.aplicar_comando("no soy dict")
    assert ok is False
    assert detalle == "Comando desconocido"
    assert eventos[-1]["cmd"] == "?"


def test_comando_ping():
    est = _estacion()
    ok, detalle, eventos = est.aplicar_comando({"cmd": "ping"})
    assert ok is True
    assert detalle == "pong"
    assert eventos[-1] == {"tipo": "comando", "cmd": "ping", "ok": True}


def test_carga_completa():
    est = _estacion()
    est.alternar_bahia("A")
    est.bahias["A"].soc = 99.99
    eventos = est.paso(6.0, 0.0, 25.0, 50.0, 1)
    tipos = []
    for evento in eventos:
        tipos.append(evento["tipo"])
    assert tipos.count("carga_completa") == 1
    assert est.bahias["A"].estado == "COMPLETA"
    eventos = est.paso(6.0, 0.0, 25.0, 50.0, 1)
    tipos = []
    for evento in eventos:
        tipos.append(evento["tipo"])
    assert "carga_completa" not in tipos
    assert est.bahias["A"].kw == 0.0
    assert est.bahias["A"].estado == "COMPLETA"


def test_lineas_lcd():
    est = _estacion()
    linea1, linea2 = est.lineas_lcd(0, False)
    assert len(linea1) == 16
    assert len(linea2) == 16
    assert linea1.startswith("A libre")
    linea1, linea2 = est.lineas_lcd(1, False)
    assert len(linea1) == 16
    assert len(linea2) == 16
    linea1, linea2 = est.lineas_lcd(1, True)
    assert len(linea1) == 16
    assert len(linea2) == 16
    assert "*" in linea2


def test_lineas_lcd_cargando():
    est = _estacion()
    est.alternar_bahia("A")
    est.paso(6.0, 0.0, 25.0, 50.0, 1)
    linea1, linea2 = est.lineas_lcd(0, False)
    assert linea1.startswith("A 15% 7.4kW")
    assert len(linea1) == 16


def test_telemetria_claves():
    est = _estacion()
    datos = est.telemetria()
    for clave in ("sol", "edif", "lim", "disp", "total", "temp", "hum", "est", "modo", "A", "B"):
        assert clave in datos
    assert datos["A"]["on"] == 0
    assert datos["A"]["st"] == "LIBRE"
