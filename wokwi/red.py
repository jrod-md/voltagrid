# Red: WiFi, hora por NTP y cliente MQTT con testamento (seccion 5 del contrato).

import time

import network
import ntptime

try:
    import ujson as json
except ImportError:
    import json

try:
    from umqtt.simple import MQTTClient
except ImportError:
    from simple import MQTTClient

import config

# Estado retenido: el LWT lo publica el broker si el Pico se cae sin avisar.
_ESTADO_OFFLINE = '{"online":false}'

# Si el NTP falla al conectar, se reintenta con esta pausa mientras haya enlace.
_REINTENTO_NTP_MS = 60_000


def _sufijo_aleatorio():
    """4 hex aleatorios para que el client_id no se repita tras un reinicio."""
    import os

    datos = os.urandom(2)
    return "{:02x}{:02x}".format(datos[0], datos[1])


class Red:
    """WiFi + MQTT. `al_comando(dict)` lo llama el cliente al recibir un cmd."""

    def __init__(self, al_comando, boot):
        self.al_comando = al_comando
        self.boot = boot
        self.conectado = False
        self.sync = False
        self._cliente = None
        self._wlan = None
        self._ultimo_ping = 0
        self._ultimo_ntp = 0

    def _abrir_wifi(self):
        """Unico punto bloqueante del firmware, y solo al intentar conectar."""
        if self._wlan is None:
            self._wlan = network.WLAN(network.STA_IF)
        self._wlan.active(True)
        if not self._wlan.isconnected():
            self._wlan.connect(config.WIFI_SSID, config.WIFI_PASS)
        limite = time.ticks_add(time.ticks_ms(), config.WIFI_TIMEOUT_S * 1000)
        while not self._wlan.isconnected():
            if time.ticks_diff(time.ticks_ms(), limite) >= 0:
                print("red: el WiFi no responde")
                return False
            time.sleep_ms(200)
        return True

    def conectar(self):
        """WiFi + NTP + MQTT. Devuelve True si queda publicando."""
        try:
            if not self._wlan or not self._wlan.isconnected():
                if not self._abrir_wifi():
                    return False
            self._sincronizar_hora()
            self._cliente = MQTTClient(
                config.DISPOSITIVO + "-" + _sufijo_aleatorio(),
                config.MQTT_BROKER,
                port=config.MQTT_PORT,
                user=config.MQTT_USER,
                password=config.MQTT_PASSWORD,
                keepalive=config.MQTT_KEEPALIVE,
                ssl_enabled=config.MQTT_SSL,
            )
            self._cliente.set_last_will(
                config.PREFIJO + "estado", _ESTADO_OFFLINE, retain=True, qos=1
            )
            self._cliente.set_callback(self._al_mensaje)
            self._cliente.connect()
            self._cliente.subscribe(config.PREFIJO + "cmd", qos=1)
            estado = {"online": True, "boot": self.boot, "ts": time.time()}
            self._cliente.publish(
                config.PREFIJO + "estado", json.dumps(estado), retain=True, qos=1
            )
            self.conectado = True
            self._ultimo_ping = time.ticks_ms()
            return True
        except Exception as error:
            print("red: sin conexion ({})".format(error))
            self._caida()
            return False

    def _sincronizar_hora(self):
        """Pone la hora por NTP. Sin ella se sigue, pero los mensajes van con
        sync=0 y el puente usa la hora de llegada en vez del ts del Pico."""
        if self.sync:
            return
        self._ultimo_ntp = time.ticks_ms()
        try:
            ntptime.settime()
            self.sync = True
        except Exception as error:
            print("red: NTP fallo ({}), se reintenta".format(error))

    def publicar(self, sufijo, datos, qos=0, retain=False):
        """Publica un dict como JSON. False si no hay enlace o falla."""
        if not self.conectado:
            return False
        try:
            self._cliente.publish(
                config.PREFIJO + sufijo, json.dumps(datos), retain=retain, qos=qos
            )
            return True
        except Exception as error:
            print("red: fallo al publicar ({})".format(error))
            self._caida()
            return False

    def revisar(self):
        """Atiende mensajes entrantes y mantiene vivo el keepalive."""
        if not self.conectado:
            return
        try:
            self._cliente.check_msg()
            limite = (config.MQTT_KEEPALIVE // 2) * 1000
            if time.ticks_diff(time.ticks_ms(), self._ultimo_ping) >= limite:
                self._cliente.ping()
                self._ultimo_ping = time.ticks_ms()
            espera_ntp = time.ticks_diff(time.ticks_ms(), self._ultimo_ntp)
            if not self.sync and espera_ntp >= _REINTENTO_NTP_MS:
                self._sincronizar_hora()
        except Exception as error:
            print("red: enlace perdido ({})".format(error))
            self._caida()

    def cortar(self):
        """Switch de red a la izquierda: corta MQTT y apaga el WiFi.

        El socket se cierra SIN DISCONNECT, asi el broker publica el testamento
        {"online":false}. conectar() vuelve a encender el WiFi."""
        self._caida()
        if self._wlan is not None:
            try:
                self._wlan.disconnect()
                self._wlan.active(False)
            except Exception:
                pass
        print("red: WiFi apagado por el switch")

    def _caida(self):
        """Cierra el socket en silencio y deja el enlace marcado como caido."""
        if self._cliente is not None and self._cliente.sock is not None:
            try:
                self._cliente.sock.close()
            except Exception:
                pass
            self._cliente.sock = None
        self.conectado = False

    def _al_mensaje(self, tema, mensaje):
        """Callback del cliente MQTT: solo dicts validos llegan a al_comando."""
        try:
            datos = json.loads(mensaje)
        except (ValueError, TypeError):
            datos = None
        if isinstance(datos, dict):
            self.al_comando(datos)
        else:
            self.al_comando({"cmd": "?", "id": None})

    def ack(self, id_cmd, ok, detalle):
        """Respuesta al comando recibido (topico cmd/ack, QoS 1)."""
        self.publicar(
            "cmd/ack",
            {"id": id_cmd, "ok": ok, "detalle": detalle, "ts": time.time()},
            qos=1,
        )
