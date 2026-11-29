# Sensores de la estacion (seccion 1 del contrato): LDR, potenciometro y DHT22.

import time

import dht
from machine import ADC, Pin

import config
import logica

# El DHT22 no soporta mas de una medida cada 2 s: se cachea el ultimo valor.
_MS_DHT = 2000


class Sensores:
    """Lee los tres sensores y entrega valores ya escalados a kW y unidades reales."""

    def __init__(self):
        self._ldr = ADC(Pin(config.PIN_LDR))
        self._pot = ADC(Pin(config.PIN_POT))
        self._dht = dht.DHT22(Pin(config.PIN_DHT))
        self._ultimo_dht = None
        self._temp = None
        self._hum = None

    def _leer_dht(self, ahora_ms):
        """Mide como mucho cada 2 s; si falla, devuelve lo ultimo cacheado."""
        if self._ultimo_dht is None or time.ticks_diff(ahora_ms, self._ultimo_dht) >= _MS_DHT:
            self._ultimo_dht = ahora_ms
            try:
                self._dht.measure()
                self._temp = self._dht.temperature()
                self._hum = self._dht.humidity()
            except OSError:
                pass  # sensor ausente o lectura corrupta: se mantiene el cache
        return (self._temp, self._hum)

    def leer(self):
        """Devuelve (solar_kw, edificio_kw, temp, hum)."""
        ratio = self._ldr.read_u16() / 65535
        if config.LDR_INVERTIDO:
            ratio = 1 - ratio
        solar = round(ratio * logica.SOLAR_MAX_KW, 1)
        ratio = self._pot.read_u16() / 65535
        edificio = round(ratio * logica.EDIFICIO_MAX_KW, 1)
        temp, hum = self._leer_dht(time.ticks_ms())
        return (solar, edificio, temp, hum)
