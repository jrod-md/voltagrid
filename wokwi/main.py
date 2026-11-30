"""VoltaGrid: firmware de la estacion de carga (Raspberry Pi Pico W).

Las interrupciones solo anotan que paso; el bucle principal decide que hacer.
"""

import gc
import os
import time

import config
import logica
from actuadores import Actuadores
from buffer import Buffer
from entradas import Entradas, Reloj
from lcd import LCD
from machine import I2C, Pin
from red import Red
from sensores import Sensores

# Cuanto hay que sostener el boton rojo para liberar la emergencia sin red.
_MS_LIBERAR_PARO = 5000

# --- Estado del firmware: lo comparten el bucle y los callbacks ---
estacion = logica.Estacion()
buffer = Buffer("buffer.jsonl", config.BUFFER_MAX)
sensores = None
entradas = None
reloj = None
actuadores = None
lcd = None
red = None
boot = ""
seq = 0
_ultimo_tick = None
_ultima_telemetria = 0
_ultimo_intento_red = None


def _nuevo_boot():
    """8 hex que identifican este arranque del Pico.

    Mezcla la hora con os.urandom porque en Wokwi el azar se repite igual en
    cada simulación: sin la hora, dos arranques tendrían el mismo boot y el
    puente descartaría los mensajes del segundo como duplicados.
    """
    azar = int.from_bytes(os.urandom(4), "big")
    return "{:08x}".format((azar ^ int(time.time())) & 0xFFFFFFFF)


def _con_sobre(mensaje):
    """Agrega la cabecera comun a cualquier mensaje MQTT."""
    global seq
    seq += 1
    mensaje["boot"] = boot
    mensaje["seq"] = seq
    mensaje["ts"] = time.time()
    if red.sync:
        mensaje["sync"] = 1
    else:
        mensaje["sync"] = 0
    mensaje["rep"] = 0
    return mensaje


def emitir(evento):
    """Publica un evento; si no hay red, lo guarda en el buffer local."""
    mensaje = {}
    _con_sobre(mensaje)
    for clave in evento:
        mensaje[clave] = evento[clave]
    if not red.publicar("eventos", mensaje, qos=1):
        buffer.guardar("eventos", mensaje)
    print("evt {} {}".format(mensaje["seq"], mensaje.get("tipo", "?")))


def enviar_telemetria(ahora_ms):
    """Telemetria cada TELEMETRIA_S con red, o al buffer cada BUFFER_TELEMETRIA_S."""
    global _ultima_telemetria
    if red.conectado:
        periodo_s = config.TELEMETRIA_S
    else:
        periodo_s = config.BUFFER_TELEMETRIA_S
    if time.ticks_diff(ahora_ms, _ultima_telemetria) < periodo_s * 1000:
        return
    _ultima_telemetria = ahora_ms
    mensaje = {}
    _con_sobre(mensaje)
    datos = estacion.telemetria()
    for clave in datos:
        mensaje[clave] = datos[clave]
    # Si no hay red, o el envío falla a mitad de camino, la lectura no se pierde.
    if not red.publicar("telemetria", mensaje, qos=0):
        buffer.guardar("telemetria", mensaje)


def aplicar_estado():
    """Refleja el estado de la estacion en los actuadores."""
    actuadores.reles(estacion.bahias["A"].kw > 0, estacion.bahias["B"].kw > 0)
    color = estacion.color_rgb()
    actuadores.rgb(color[0], color[1], color[2], color[3])
    actuadores.patron(estacion.patron_buzzer())


def al_comando(cmd):
    """Comando MQTT: se aplica, se responde con ack y se emiten sus eventos."""
    ok, detalle, eventos = estacion.aplicar_comando(cmd)
    red.ack(cmd.get("id"), ok, detalle)
    for evento in eventos:
        emitir(evento)
    aplicar_estado()


def publicar_guardado(tipo, payload):
    """Callback del buffer: los eventos salen con QoS 1 y la telemetria con 0."""
    if tipo == "eventos":
        return red.publicar(tipo, payload, qos=1)
    return red.publicar(tipo, payload, qos=0)


def _procesar_entradas(ahora_ms):
    """Vacia la cola de interrupciones: aqui SI se decide y se actua."""
    global _ultimo_intento_red
    for nombre, t in entradas.tomar():
        if nombre == "A" or nombre == "B":
            for evento in estacion.alternar_bahia(nombre):
                emitir(evento)
            actuadores.pitido_corto()
        elif nombre == "PARO":
            for evento in estacion.pulsar_paro():
                emitir(evento)
            aplicar_estado()
        elif nombre == "RED_ON":
            _ultimo_intento_red = None  # el proximo intento es ya
    # El corte sigue el nivel del switch, no cada flanco: un rebote no puede
    # duplicar el evento ni dejar el enlace arriba con el switch apagado.
    if red.conectado and not entradas.red_habilitada():
        red.cortar()
        emitir({"tipo": "red_caida"})
    if entradas.paro_sostenido(_MS_LIBERAR_PARO):
        for evento in estacion.sostener_paro():
            emitir(evento)
            actuadores.pitido_corto()
            aplicar_estado()


def _tick(ahora_ms):
    """Un tick de control: sensores -> logica -> actuadores -> LCD -> telemetria."""
    global _ultimo_tick
    if _ultimo_tick is None:
        dt_s = config.TICK_MS / 1000
    else:
        dt_s = time.ticks_diff(ahora_ms, _ultimo_tick) / 1000
    _ultimo_tick = ahora_ms
    solar, edificio, temp, hum = sensores.leer()
    for evento in estacion.paso(solar, edificio, temp, hum, dt_s):
        emitir(evento)
    aplicar_estado()
    if lcd is not None:
        pagina = (ahora_ms // 3000) % 2
        lineas = estacion.lineas_lcd(pagina, not red.conectado)
        lcd.escribir(0, lineas[0])
        lcd.escribir(1, lineas[1])
    enviar_telemetria(ahora_ms)
    gc.collect()


def _reconectar(ahora_ms):
    """Reintenta el enlace cada REINTENTO_RED_S si el switch lo permite."""
    global _ultimo_intento_red
    if not entradas.red_habilitada() or red.conectado:
        return
    if _ultimo_intento_red is not None:
        espera = config.REINTENTO_RED_S * 1000
        if time.ticks_diff(ahora_ms, _ultimo_intento_red) < espera:
            return
    _ultimo_intento_red = ahora_ms
    print("red: conectando WiFi y MQTT...")
    if red.conectar():
        print("red: conectado, reenviando {} mensajes".format(buffer.pendientes()))
        emitir({"tipo": "red_restaurada", "pendientes": buffer.pendientes()})


def _revisar_red():
    """Atiende MQTT y vacia el buffer de a LOTE_REENVIO mensajes por vuelta."""
    if not red.conectado:
        return
    red.revisar()
    if buffer.pendientes() > 0:
        buffer.reenviar(publicar_guardado, config.LOTE_REENVIO)


def _crear_lcd():
    """El LCD es opcional: si el I2C falla, el control sigue sin panel."""
    try:
        i2c = I2C(0, sda=Pin(config.PIN_SDA), scl=Pin(config.PIN_SCL), freq=400000)
        return LCD(i2c, config.LCD_ADDR)
    except Exception as error:
        print("lcd: no disponible ({})".format(error))
        return None


def main():
    """Arranca el hardware y entra en el bucle principal (no sale nunca)."""
    global boot, seq, sensores, entradas, reloj, actuadores, lcd, red
    global _ultimo_tick, _ultima_telemetria, _ultimo_intento_red

    boot = _nuevo_boot()
    seq = 0
    _ultimo_tick = None
    _ultima_telemetria = 0
    _ultimo_intento_red = None
    sensores = Sensores()
    entradas = Entradas()
    reloj = Reloj(config.TICK_MS)
    actuadores = Actuadores()
    lcd = _crear_lcd()
    if lcd is not None:
        lcd.escribir(0, "VoltaGrid")
        lcd.escribir(1, "Iniciando...")
    red = Red(al_comando, boot)
    if entradas.red_habilitada():
        _ultimo_intento_red = time.ticks_ms()
        red.conectar()
        if red.sync:
            # Ya hay hora real (NTP): el boot queda único entre simulaciones.
            boot = _nuevo_boot()
            red.boot = boot
    emitir({"tipo": "arranque"})

    while True:
        try:
            ahora_ms = time.ticks_ms()
            _procesar_entradas(ahora_ms)
            if reloj.tomar_tick():
                _tick(ahora_ms)
            _reconectar(ahora_ms)
            _revisar_red()
            actuadores.actualizar(time.ticks_ms())
            time.sleep_ms(20)
        except KeyboardInterrupt:
            actuadores.apagar_todo()
            return
        except Exception as error:
            # Un fallo de red no puede tumbar el control de la estacion.
            print("bucle: {}".format(error))
            time.sleep_ms(200)


main()
