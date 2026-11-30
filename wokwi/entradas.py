# Entradas con interrupcion y reloj de tick (seccion 2 del contrato).
# Los handlers SOLO anotan (nombre, ticks_ms): nada de hardware ni prints aqui.

import time

import config
import machine

_MS_ANTIRREBOTE_BOTON = 250
_MS_ANTIRREBOTE_SWITCH = 100
_MAX_COLA = 16


class Entradas:
    """Botones y switch de red: la interrupcion deja una tupla en la cola."""

    def __init__(self):
        self._cola = []
        self._ultimo = {}
        self._paro_desde = None
        self._paro_borde = None
        self._btn_a = machine.Pin(config.PIN_BTN_A, machine.Pin.IN, machine.Pin.PULL_UP)
        self._btn_b = machine.Pin(config.PIN_BTN_B, machine.Pin.IN, machine.Pin.PULL_UP)
        self._paro = machine.Pin(config.PIN_PARO, machine.Pin.IN, machine.Pin.PULL_UP)
        self._red = machine.Pin(config.PIN_RED, machine.Pin.IN, machine.Pin.PULL_UP)
        self._btn_a.irq(trigger=machine.Pin.IRQ_FALLING, handler=self._irq_boton_a)
        self._btn_b.irq(trigger=machine.Pin.IRQ_FALLING, handler=self._irq_boton_b)
        self._paro.irq(
            trigger=machine.Pin.IRQ_FALLING | machine.Pin.IRQ_RISING,
            handler=self._irq_paro,
        )
        self._red.irq(
            trigger=machine.Pin.IRQ_FALLING | machine.Pin.IRQ_RISING,
            handler=self._irq_red,
        )

    def _anotar(self, grupo, nombre, ms):
        """Antirrebote por grupo y una sola linea: el handler no hace nada mas."""
        ahora = time.ticks_ms()
        ultimo = self._ultimo.get(grupo)
        if ultimo is not None and time.ticks_diff(ahora, ultimo) < ms:
            return
        self._ultimo[grupo] = ahora
        if len(self._cola) < _MAX_COLA:
            self._cola.append((nombre, ahora))

    def _irq_boton_a(self, pin):
        self._anotar("A", "A", _MS_ANTIRREBOTE_BOTON)

    def _irq_boton_b(self, pin):
        self._anotar("B", "B", _MS_ANTIRREBOTE_BOTON)

    def _irq_paro(self, pin):
        # Anota la pulsacion y desde cuando esta hundido. Los rebotes al soltar
        # no cuentan como otra pulsacion: volverian a activar el paro.
        ahora = time.ticks_ms()
        borde = self._paro_borde
        estaba_hundido = self._paro_desde is not None
        self._paro_borde = ahora
        if pin.value() == 1:
            self._paro_desde = None
        elif not estaba_hundido:
            self._paro_desde = ahora
        if estaba_hundido:
            return
        if borde is not None and time.ticks_diff(ahora, borde) < _MS_ANTIRREBOTE_BOTON:
            return
        self._anotar("PARO", "PARO", _MS_ANTIRREBOTE_BOTON)

    def _irq_red(self, pin):
        # El switch manda 1 con internet y 0 cuando se simula la caida.
        if pin.value() == 1:
            self._anotar("RED", "RED_ON", _MS_ANTIRREBOTE_SWITCH)
        else:
            self._anotar("RED", "RED_OFF", _MS_ANTIRREBOTE_SWITCH)

    def tomar(self):
        """Devuelve lo anotado y deja la cola vacia (intercambio atomico)."""
        estado = machine.disable_irq()
        anteriores = self._cola
        self._cola = []
        machine.enable_irq(estado)
        return anteriores

    def paro_sostenido(self, ms):
        """True si el boton rojo lleva `ms` hundido. Se consulta en cada vuelta."""
        if self._paro.value() == 1:
            self._paro_desde = None  # por si se perdio el borde de soltar
            return False
        desde = self._paro_desde
        return desde is not None and time.ticks_diff(time.ticks_ms(), desde) >= ms

    def red_habilitada(self):
        """True si el switch dice que hay internet."""
        return self._red.value() == 1


class Reloj:
    """Timer periodico: el callback solo levanta la bandera del tick."""

    def __init__(self, periodo_ms):
        self._tick = False
        self._timer = machine.Timer(
            period=periodo_ms, mode=machine.Timer.PERIODIC, callback=self._callback
        )

    def _callback(self, timer):
        self._tick = True

    def tomar_tick(self):
        """True (y limpia la bandera) si el timer ha marcado un tick."""
        if self._tick:
            self._tick = False
            return True
        return False
