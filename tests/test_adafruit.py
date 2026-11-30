"""Pruebas de la cola y la traducción de Adafruit IO."""

from backend.adafruit import ColaAdafruit, EspejoAdafruit, texto_evento, traducir_comando

TELEMETRIA = {
    "sol": 6.8, "edif": 3.2, "total": 11.1, "temp": 31.5, "est": "LIMITADO",
    "A": {"soc": 45.2}, "B": {"soc": 80.1},
}


class RelojFalso:
    """Reloj monotónico controlado por el test."""

    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


# --- texto_evento -------------------------------------------------------

def test_texto_conectado():
    assert texto_evento({"tipo": "conectado", "bahia": "A", "soc_ini": 42.4}) == \
        "Carro conectado en bahía A (42%)"


def test_texto_desconectado():
    texto = texto_evento({"tipo": "desconectado", "bahia": "B", "kwh": 3.14, "kwh_solar": 2.05})
    assert texto == "Bahía B liberada: 3.1 kWh (2.0 solar)"


def test_texto_comando_ok():
    assert texto_evento({"tipo": "comando", "cmd": "pausar", "ok": True}) == \
        "Comando pausar: aplicado"


def test_texto_comando_rechazado():
    assert texto_evento({"tipo": "comando", "cmd": "pausar", "ok": False}) == \
        "Comando pausar: rechazado"


def test_texto_reenviado():
    assert texto_evento({"tipo": "arranque", "rep": 1}) == "Estación encendida (reenviado)"


def test_texto_campos_faltantes_no_lanza():
    tipos = ("arranque", "conectado", "desconectado", "carga_completa", "emergencia",
             "emergencia_liberada", "falla", "falla_liberada", "red_caida",
             "red_restaurada", "comando", "otro")
    for tipo in tipos:
        texto = texto_evento({"tipo": tipo})
        assert isinstance(texto, str)
        assert len(texto) <= 80
    assert texto_evento({}) == "?"
    assert texto_evento({"tipo": "falla"}) == "Falla por temperatura (0 °C)"


# --- traducir_comando ---------------------------------------------------

def test_traducir_comandos():
    assert traducir_comando("comandos", "pausar_A") == {"cmd": "pausar", "bahia": "A"}
    assert traducir_comando("comandos", "reanudar_A") == {"cmd": "reanudar", "bahia": "A"}
    assert traducir_comando("comandos", "pausar_B") == {"cmd": "pausar", "bahia": "B"}
    assert traducir_comando("comandos", "reanudar_B") == {"cmd": "reanudar", "bahia": "B"}
    assert traducir_comando("comandos", "solar_on") == {"cmd": "modo", "valor": "solar"}
    assert traducir_comando("comandos", "solar_off") == {"cmd": "modo", "valor": "normal"}
    assert traducir_comando("comandos", "reset") == {"cmd": "reset"}


def test_traducir_valor_raro():
    assert traducir_comando("comandos", "otra_cosa") is None
    assert traducir_comando("otro", "pausar_A") is None


def test_traducir_limite():
    assert traducir_comando("limite-red", "9.5") == {"cmd": "limite", "valor": 9.5}
    assert traducir_comando("limite-red", "50") is None
    assert traducir_comando("limite-red", "abc") is None


# --- ColaAdafruit -------------------------------------------------------

def test_telemetria_dentro_del_intervalo_se_ignora():
    reloj = RelojFalso()
    cola = ColaAdafruit(intervalo_s=20, max_por_min=25, reloj=reloj)
    cola.telemetria(TELEMETRIA)
    assert len(cola.tomar()) == 7
    reloj.t = 5
    cola.telemetria(TELEMETRIA)
    assert cola.tomar() == []
    reloj.t = 25
    cola.telemetria(TELEMETRIA)
    assert len(cola.tomar()) == 7


def test_cupo_por_minuto():
    reloj = RelojFalso()
    cola = ColaAdafruit(intervalo_s=20, max_por_min=5, reloj=reloj)
    for i in range(30):
        cola.evento(f"e{i}")
    assert len(cola.tomar()) == 5
    assert cola.tomar() == []
    reloj.t = 61
    assert len(cola.tomar()) == 5


def test_eventos_antes_que_telemetria():
    reloj = RelojFalso()
    cola = ColaAdafruit(intervalo_s=20, max_por_min=25, reloj=reloj)
    cola.telemetria(TELEMETRIA)
    cola.evento("hola")
    datos = cola.tomar()
    assert datos[0] == ("eventos", "hola")
    assert datos[1][0] == "solar-kw"


# --- EspejoAdafruit -----------------------------------------------------

def _espejo(modo="normal", lim=11.0):
    """Espejo ya sincronizado con la estación."""
    reloj = RelojFalso()
    espejo = EspejoAdafruit(reloj)
    espejo.telemetria({"modo": modo, "lim": lim})
    for feed, valor in espejo.tomar(25):
        assert espejo.entrante(feed, valor) is False
    reloj.t = 100
    return espejo, reloj


def test_al_arrancar_publica_el_estado_real_y_luego_calla():
    espejo = EspejoAdafruit(RelojFalso())
    espejo.telemetria({"modo": "solar", "lim": 15.0})
    assert espejo.tomar(25) == [("comandos", "solar_on"), ("limite-red", "15.0")]
    espejo.telemetria({"modo": "solar", "lim": 15.0})
    assert espejo.tomar(25) == []


def test_cambio_en_el_panel_se_refleja_y_su_eco_no_es_una_orden():
    espejo, _ = _espejo(modo="solar")
    espejo.telemetria({"modo": "normal", "lim": 8.5})
    assert espejo.tomar(25) == [("comandos", "solar_off"), ("limite-red", "8.5")]
    assert espejo.entrante("comandos", "solar_off") is False
    assert espejo.entrante("limite-red", "8.5") is False
    # El segundo valor igual ya no es eco: lo mandó una persona.
    assert espejo.entrante("comandos", "solar_off") is True


def test_orden_de_adafruit_no_se_revierte_mientras_llega_al_pico():
    espejo, reloj = _espejo()
    assert espejo.entrante("comandos", "solar_on") is True
    assert espejo.entrante("limite-red", "5") is True
    reloj.t += 5
    espejo.telemetria({"modo": "normal", "lim": 11.0})
    assert espejo.tomar(25) == []
    reloj.t += 60
    espejo.telemetria({"modo": "solar", "lim": 5.0})
    assert espejo.tomar(25) == []


def test_orden_que_nunca_se_aplico_devuelve_el_control_a_lo_real():
    espejo, reloj = _espejo()
    espejo.entrante("comandos", "solar_on")
    reloj.t += 15
    espejo.telemetria({"modo": "normal", "lim": 11.0})
    assert espejo.tomar(25) == [("comandos", "solar_off")]


def test_otro_boton_no_apaga_el_toggle():
    """`comandos` es compartido: pausar_A dejaba el toggle en OFF en modo solar."""
    espejo, _ = _espejo(modo="solar")
    assert espejo.entrante("comandos", "pausar_A") is True
    espejo.telemetria({"modo": "solar", "lim": 11.0})
    assert espejo.tomar(25) == [("comandos", "solar_on")]


def test_otro_boton_en_modo_normal_no_gasta_datos():
    espejo, _ = _espejo()
    espejo.entrante("comandos", "reset")
    espejo.telemetria({"modo": "normal", "lim": 11.0})
    assert espejo.tomar(25) == []


def test_orden_nueva_descarta_lo_que_iba_a_publicarse():
    espejo, _ = _espejo()
    espejo.telemetria({"modo": "solar", "lim": 11.0})
    assert espejo.entrante("comandos", "solar_off") is True
    assert espejo.tomar(25) == []


def test_eco_vencido_es_una_orden():
    espejo, reloj = _espejo()
    espejo.telemetria({"modo": "solar", "lim": 11.0})
    espejo.tomar(25)
    reloj.t += 30
    assert espejo.entrante("comandos", "solar_on") is True


def test_ordenes_de_adafruit_gastan_cupo():
    """Adafruit cuenta las pulsaciones del dashboard en sus 30 datos por minuto."""
    cola = ColaAdafruit(max_por_min=2, reloj=RelojFalso())
    assert cola.recibido("comandos", "pausar_A") is True
    cola.evento("uno")
    cola.evento("dos")
    assert cola.tomar() == [("eventos", "uno")]
    assert cola.tomar() == []


def test_controles_respetan_el_cupo_y_van_primero():
    reloj = RelojFalso()
    cola = ColaAdafruit(intervalo_s=20, max_por_min=2, reloj=reloj)
    cola.evento("hola")
    cola.telemetria(dict(TELEMETRIA, modo="solar", lim=11.0))
    assert cola.tomar() == [("comandos", "solar_on"), ("limite-red", "11.0")]
    assert cola.tomar() == []
    reloj.t = 61
    assert cola.tomar()[0] == ("eventos", "hola")
