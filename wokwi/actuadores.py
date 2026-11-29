# Actuadores: reles, LED RGB y buzzer (seccion 1 del contrato).
# Nada bloquea: los patrones se calculan en actualizar() segun el reloj del bucle.

import time

from machine import Pin, PWM

import config

_CICLO_RGB_MS = 500
_MS_PITIDO_CORTO = 80
_MS_CICLO_PITIDOS = 2000
_MS_SIRENA = 400
_DUTY = 32768


class Actuadores:
    """Salidas fisicas de la estacion; todo se aplica desde actualizar()."""

    def __init__(self):
        self._rele_a = Pin(config.PIN_RELE_A, Pin.OUT)
        self._rele_b = Pin(config.PIN_RELE_B, Pin.OUT)
        self._r = Pin(config.PIN_R, Pin.OUT)
        self._g = Pin(config.PIN_G, Pin.OUT)
        self._b = Pin(config.PIN_B, Pin.OUT)
        self._buzzer = PWM(Pin(config.PIN_BUZZER))
        self._rele_a.value(0)
        self._rele_b.value(0)
        self._r.value(0)
        self._g.value(0)
        self._b.value(0)
        self._buzzer.duty_u16(0)
        self._color = (0, 0, 0, False)
        self._rgb_salida = (0, 0, 0, False)
        self._patron = None
        self._patron_inicio = 0
        self._pitido_hasta = 0
        self._freq = 0
        self._duty = 0

    def reles(self, a, b):
        """1 = contactor cerrado (cargando), 0 = abierto."""
        if a:
            self._rele_a.value(1)
        else:
            self._rele_a.value(0)
        if b:
            self._rele_b.value(1)
        else:
            self._rele_b.value(0)

    def rgb(self, r, g, b, parpadeo):
        """Guarda el color pedido; la salida real la pone actualizar()."""
        self._color = (r, g, b, parpadeo)

    def patron(self, nombre):
        """None, 'sirena' o 'pitidos'. Al cambiar, reinicia la fase del patron."""
        if nombre == self._patron:
            return
        self._patron = nombre
        self._patron_inicio = time.ticks_ms()

    def pitido_corto(self):
        """Aviso de 80 ms sin bloquear: solo se apunta hasta cuando sonar."""
        self._pitido_hasta = time.ticks_add(time.ticks_ms(), _MS_PITIDO_CORTO)

    def _aplicar_rgb(self, ahora_ms):
        r, g, b, parpadeo = self._color
        encendido = True
        if parpadeo and ahora_ms % _CICLO_RGB_MS >= _CICLO_RGB_MS // 2:
            encendido = False
        salida = (r, g, b, encendido)
        if salida == self._rgb_salida:
            return  # sin cambios: no se toca el puerto
        self._rgb_salida = salida
        if encendido:
            self._r.value(r)
            self._g.value(g)
            self._b.value(b)
        else:
            self._r.value(0)
            self._g.value(0)
            self._b.value(0)

    def _aplicar_tono(self, freq, duty):
        """Solo llama a freq()/duty_u16() cuando el valor cambia."""
        if freq > 0 and freq != self._freq:
            self._freq = freq
            self._buzzer.freq(freq)
        if duty != self._duty:
            self._duty = duty
            self._buzzer.duty_u16(duty)

    def _aplicar_buzzer(self, ahora_ms):
        if self._patron == "sirena":
            fase = time.ticks_diff(ahora_ms, self._patron_inicio) // _MS_SIRENA
            if fase % 2 == 0:
                self._aplicar_tono(1800, _DUTY)
            else:
                self._aplicar_tono(900, _DUTY)
            return
        if self._patron == "pitidos":
            fase = time.ticks_diff(ahora_ms, self._patron_inicio) % _MS_CICLO_PITIDOS
            if (0 <= fase < 150) or (300 <= fase < 450) or (600 <= fase < 750):
                self._aplicar_tono(2500, _DUTY)
            else:
                self._aplicar_tono(0, 0)
            return
        if time.ticks_diff(ahora_ms, self._pitido_hasta) < 0:
            self._aplicar_tono(2000, _DUTY)
            return
        self._aplicar_tono(0, 0)

    def actualizar(self, ahora_ms):
        """Se llama en cada vuelta del bucle: RGB y buzzer sin bloquear."""
        self._aplicar_rgb(ahora_ms)
        self._aplicar_buzzer(ahora_ms)

    def apagar_todo(self):
        """Deja todas las salidas en reposo (al salir del programa)."""
        self.reles(False, False)
        self._color = (0, 0, 0, False)
        self._rgb_salida = (0, 0, 0, False)
        self._r.value(0)
        self._g.value(0)
        self._b.value(0)
        self._patron = None
        self._pitido_hasta = time.ticks_ms()
        self._aplicar_tono(0, 0)
