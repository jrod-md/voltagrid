"""Pruebas del botón de paro en wokwi/entradas.py con un `machine` simulado."""

import importlib
import sys
import time
import types
from pathlib import Path

import pytest

WOKWI = Path(__file__).resolve().parents[1] / "wokwi"


class PinFalso:
    IN = PULL_UP = 0
    IRQ_FALLING = 1
    IRQ_RISING = 2

    def __init__(self, numero, *_):
        self.nivel = 1
        self.handler = None

    def irq(self, trigger, handler):
        self.handler = handler

    def value(self):
        return self.nivel


class Boton:
    """Botón rojo de mentira con reloj controlado."""

    def __init__(self, entradas, reloj):
        self.entradas = entradas
        self.reloj = reloj

    def borde(self, nivel):
        self.entradas._paro.nivel = nivel
        self.entradas._paro.handler(self.entradas._paro)

    def pulsaciones(self):
        return [nombre for nombre, _ in self.entradas.tomar()]


@pytest.fixture
def boton(monkeypatch):
    machine = types.SimpleNamespace(Pin=PinFalso, disable_irq=lambda: 0,
                                    enable_irq=lambda _: None)
    config = types.SimpleNamespace(PIN_BTN_A=10, PIN_BTN_B=11, PIN_PARO=12, PIN_RED=13)
    monkeypatch.setitem(sys.modules, "machine", machine)
    monkeypatch.setitem(sys.modules, "config", config)
    monkeypatch.syspath_prepend(str(WOKWI))
    sys.modules.pop("entradas", None)
    reloj = types.SimpleNamespace(ms=1000)
    monkeypatch.setattr(time, "ticks_ms", lambda: reloj.ms, raising=False)
    monkeypatch.setattr(time, "ticks_diff", lambda a, b: a - b, raising=False)
    entradas = importlib.import_module("entradas").Entradas()
    yield Boton(entradas, reloj)
    sys.modules.pop("entradas", None)


def test_pulsacion_con_rebotes_cuenta_una_vez(boton):
    for nivel in (0, 1, 0, 1, 0):
        boton.borde(nivel)
        boton.reloj.ms += 1
    assert boton.pulsaciones() == ["PARO"]


def test_toque_tan_rapido_que_ya_se_solto_igual_para(boton):
    """El paro no se puede perder aunque el pin ya esté en alto al leerlo."""
    boton.borde(1)
    assert boton.pulsaciones() == ["PARO"]


def test_sostenido_solo_despues_del_tiempo(boton):
    boton.borde(0)
    boton.reloj.ms += 4999
    assert boton.entradas.paro_sostenido(5000) is False
    boton.reloj.ms += 1
    assert boton.entradas.paro_sostenido(5000) is True


def test_soltar_y_volver_a_pulsar_reinicia_la_cuenta(boton):
    """Aunque el bucle esté bloqueado y nadie consulte entre medio."""
    boton.borde(0)
    boton.reloj.ms += 4000
    boton.borde(1)
    boton.reloj.ms += 500
    boton.borde(0)
    boton.reloj.ms += 1000
    assert boton.entradas.paro_sostenido(5000) is False


def test_rebotes_al_soltar_no_vuelven_a_parar(boton):
    boton.borde(0)
    assert boton.pulsaciones() == ["PARO"]
    boton.reloj.ms += 6000
    for nivel in (1, 0, 1):
        boton.borde(nivel)
        boton.reloj.ms += 2
    assert boton.pulsaciones() == []
    boton.reloj.ms += 1000
    boton.borde(0)
    assert boton.pulsaciones() == ["PARO"]


def test_si_se_pierde_el_borde_de_soltar_se_puede_volver_a_parar(boton):
    boton.borde(0)
    boton.pulsaciones()
    boton.entradas._paro.nivel = 1  # soltado sin interrupción
    boton.reloj.ms += 1000
    assert boton.entradas.paro_sostenido(5000) is False
    boton.borde(0)
    assert boton.pulsaciones() == ["PARO"]
