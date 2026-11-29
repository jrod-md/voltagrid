# Driver minimo HD44780 por I2C (PCF8574), como el lcd1602 de Wokwi.
# Mapeo del backpack: P0=RS, P1=RW, P2=EN, P3=luz, P4..P7=D4..D7.

import time

_RS = 0x01
_RW = 0x02
_EN = 0x04
_LUZ = 0x08


class LCD:
    """Pantalla 16x2: inicializacion en 4 bits y escritura cacheada por linea."""

    def __init__(self, i2c, addr=0x27):
        self._i2c = i2c
        self._addr = addr
        self._luz = _LUZ
        self._lineas = [None, None]
        time.sleep_ms(50)
        # Secuencia estandar de arranque en modo 4 bits (nibbles 0x3 x3 y 0x2).
        self._nibble(0x03, False)
        time.sleep_ms(5)
        self._nibble(0x03, False)
        time.sleep_ms(1)
        self._nibble(0x03, False)
        time.sleep_ms(1)
        self._nibble(0x02, False)
        self._cmd(0x28)  # 4 bits, 2 lineas
        self._cmd(0x0C)  # display on, cursor off
        self._cmd(0x06)  # incremento de cursor
        self._cmd(0x01)  # clear
        time.sleep_ms(2)

    def _pulso(self, dato):
        """EN=1 y EN=0: el HD44780 captura el nibble en el flanco de bajada."""
        self._i2c.writeto(self._addr, bytes([dato | _EN]))
        time.sleep_us(1)
        self._i2c.writeto(self._addr, bytes([dato & ~_EN]))
        time.sleep_us(50)

    def _nibble(self, valor, rs):
        dato = ((valor & 0x0F) << 4) | self._luz
        if rs:
            dato = dato | _RS
        self._pulso(dato)

    def _cmd(self, valor):
        self._nibble(valor >> 4, False)
        self._nibble(valor, False)

    def _dato(self, valor):
        self._nibble(valor >> 4, True)
        self._nibble(valor, True)

    def _solo_ascii(self, texto):
        """El LCD solo tiene ASCII: lo que no lo sea se sustituye por '?'."""
        salida = ""
        for caracter in texto:
            if 32 <= ord(caracter) <= 126:
                salida += caracter
            else:
                salida += "?"
        return salida

    def escribir(self, fila, texto):
        """Escribe una fila de 16 caracteres; si no cambia, no reescribe."""
        if fila != 0 and fila != 1:
            return
        linea = "{:<16}".format(self._solo_ascii(texto))[:16]
        if self._lineas[fila] == linea:
            return  # reescribir lo mismo produce parpadeo
        self._lineas[fila] = linea
        if fila == 0:
            self._cmd(0x80)
        else:
            self._cmd(0x80 | 0x40)
        for i in range(16):
            self._dato(ord(linea[i]))

    def limpiar(self):
        self._cmd(0x01)
        time.sleep_ms(2)
        self._lineas = [None, None]
