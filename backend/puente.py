"""Puente VoltaGrid: EMQX ↔ SQLite ↔ Adafruit IO ↔ web."""

import json
import logging
import os
import threading
import time

import paho.mqtt.client as mqtt

from .adafruit import ColaAdafruit, texto_evento, traducir_comando
from .api import Difusor, crear_servidor
from .config import cargar
from .db import BaseDatos
from .validacion import validar_ack, validar_evento, validar_telemetria


class Puente:
    """Procesa los mensajes MQTT, los guarda y los difunde."""

    def __init__(self, config, db, difusor, cola_aio=None, publicar_emqx=None, reloj=time.time):
        self.config = config
        self.db = db
        self.difusor = difusor
        self.cola_aio = cola_aio
        self.publicar_emqx = publicar_emqx or (lambda topic, payload, qos: None)
        self.reloj = reloj
        self.ultimo = {"telemetria": None, "online": None, "actualizado": None}
        self._contador = 0
        self._lock = threading.Lock()

    # --- entrada MQTT ---------------------------------------------------

    def procesar(self, topic, payload):
        """Procesa un mensaje MQTT entrante."""
        partes = topic.split("/")
        if len(partes) < 3:
            logging.warning("Tópico inesperado: %s", topic)
            return
        dispositivo = partes[1]
        sufijo = "/".join(partes[2:])
        try:
            datos = json.loads(payload.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            logging.warning("JSON inválido en %s", topic)
            return
        if not isinstance(datos, dict):
            logging.warning("Mensaje no es dict en %s", topic)
            return
        ts_recibido = self.reloj()
        if sufijo == "telemetria":
            self._telemetria(dispositivo, datos, ts_recibido)
        elif sufijo == "eventos":
            self._evento(dispositivo, datos, ts_recibido)
        elif sufijo == "estado":
            self._estado(datos)
        elif sufijo == "cmd/ack":
            self._ack(datos, ts_recibido)
        # cualquier otro sufijo (incluido "cmd") se ignora

    def _telemetria(self, dispositivo, datos, ts_recibido):
        ok, error = validar_telemetria(datos)
        if not ok:
            logging.warning("Telemetría inválida: %s", error)
            return
        if not self.db.guardar_lectura(dispositivo, datos, ts_recibido):
            return
        if datos.get("rep") == 0:
            self.ultimo["telemetria"] = datos
            self.ultimo["actualizado"] = ts_recibido
            self.difusor.publicar("telemetria", datos)
            if self.cola_aio:
                self.cola_aio.telemetria(datos)
        else:
            self.difusor.publicar("reenviado", datos)

    def _evento(self, dispositivo, datos, ts_recibido):
        ok, error = validar_evento(datos)
        if not ok:
            logging.warning("Evento inválido: %s", error)
            return
        if not self.db.guardar_evento(dispositivo, datos, ts_recibido):
            return
        texto = texto_evento(datos)
        self.difusor.publicar("evento", dict(datos, texto=texto))
        if self.cola_aio:
            self.cola_aio.evento(texto)

    def _estado(self, datos):
        if isinstance(datos.get("online"), bool):
            self.ultimo["online"] = datos["online"]
            self.difusor.publicar("estado", {"online": datos["online"]})

    def _ack(self, datos, ts_recibido):
        ok, error = validar_ack(datos)
        if not ok:
            logging.warning("Ack inválido: %s", error)
            return
        # El ack nunca pasa por el buffer, así que la hora de llegada es la real
        # (el reloj del Pico puede estar sin NTP).
        self.db.actualizar_ack(datos["id"], datos["ok"], datos["detalle"], ts_recibido)
        self.difusor.publicar("ack", datos)

    # --- salida de comandos ---------------------------------------------

    def enviar_comando(self, cmd, origen):
        """Registra y publica un comando; devuelve su id."""
        with self._lock:
            self._contador += 1
            numero = self._contador
        cmd_id = f"c-{int(self.reloj())}-{numero}"
        payload = dict(cmd)
        payload["id"] = cmd_id
        parametros = {clave: valor for clave, valor in cmd.items() if clave != "cmd"}
        self.db.registrar_comando(cmd_id, self.config.dispositivo, origen,
                                  cmd["cmd"], parametros, self.reloj())
        topic = f"{self.config.prefijo_base}/{self.config.dispositivo}/cmd"
        self.publicar_emqx(topic, json.dumps(payload), 1)
        self.difusor.publicar("comando", {"id": cmd_id, "origen": origen, **cmd})
        return cmd_id


def main():
    """Arranca el puente: EMQX, Adafruit IO, base de datos y web."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    config = cargar()
    if not config.emqx_host:
        logging.error("Falta EMQX_HOST en .env")
        raise SystemExit(1)

    db = BaseDatos(config.db_ruta)
    difusor = Difusor()
    cola_aio = None
    if config.adafruit_habilitado:
        cola_aio = ColaAdafruit(config.aio_intervalo_s, config.aio_max_min)
    else:
        logging.info("Adafruit IO desactivado")

    cliente = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id="voltagrid-puente-" + os.urandom(2).hex(),
    )
    cliente.username_pw_set(config.emqx_usuario, config.emqx_clave)
    if config.emqx_tls:
        cliente.tls_set()
    cliente.reconnect_delay_set(1, 30)

    def publicar_emqx(topic, payload, qos):
        cliente.publish(topic, payload, qos)

    puente = Puente(config, db, difusor, cola_aio, publicar_emqx)
    base = config.prefijo_base

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            logging.error("Error al conectar con EMQX: %s", reason_code)
            return
        for filtro in (f"{base}/+/telemetria", f"{base}/+/eventos",
                       f"{base}/+/estado", f"{base}/+/cmd/ack"):
            client.subscribe(filtro, qos=1)
        logging.info("Conectado a EMQX")

    def on_disconnect(client, userdata, flags, reason_code, properties):
        logging.warning("Desconectado de EMQX: %s", reason_code)

    def on_message(client, userdata, msg):
        try:
            puente.procesar(msg.topic, msg.payload)
        except Exception:
            logging.exception("Error procesando %s", msg.topic)

    cliente.on_connect = on_connect
    cliente.on_disconnect = on_disconnect
    cliente.on_message = on_message

    cliente_aio = None
    if cola_aio is not None:
        usuario = config.aio_usuario
        cliente_aio = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id="voltagrid-aio-" + os.urandom(2).hex(),
        )
        cliente_aio.username_pw_set(usuario, config.aio_clave)
        cliente_aio.tls_set()

        def on_connect_aio(client, userdata, flags, reason_code, properties):
            if reason_code.is_failure:
                logging.error("Error al conectar con Adafruit IO: %s", reason_code)
                return
            for filtro in (f"{usuario}/feeds/comandos", f"{usuario}/feeds/limite-red",
                           f"{usuario}/throttle", f"{usuario}/errors"):
                client.subscribe(filtro)
            logging.info("Conectado a Adafruit IO")

        def on_message_aio(client, userdata, msg):
            if msg.topic.endswith("/throttle") or msg.topic.endswith("/errors"):
                logging.warning("Adafruit IO: %s", msg.payload.decode("utf-8", "replace"))
                return
            feed = msg.topic.rsplit("/", 1)[-1]
            valor = msg.payload.decode("utf-8", "replace")
            cmd = traducir_comando(feed, valor)
            if cola_aio.recibido(feed, valor) and cmd:
                puente.enviar_comando(cmd, "adafruit")
                logging.info("Comando de Adafruit IO: %s", cmd)

        cliente_aio.on_connect = on_connect_aio
        cliente_aio.on_message = on_message_aio
        cliente_aio.connect_async("io.adafruit.com", 8883, keepalive=60)
        cliente_aio.loop_start()

    servidor = crear_servidor(puente, config.http_host, config.http_puerto)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    logging.info("Web en http://%s:%s", config.http_host, config.http_puerto)

    cliente.connect_async(config.emqx_host, config.emqx_port, keepalive=60)
    cliente.loop_start()

    try:
        while True:
            if cola_aio is not None and cliente_aio is not None and cliente_aio.is_connected():
                for feed, valor in cola_aio.tomar():
                    cliente_aio.publish(f"{config.aio_usuario}/feeds/{feed}", str(valor))
            time.sleep(1)
    except KeyboardInterrupt:
        logging.info("Interrupción recibida")
    finally:
        servidor.shutdown()
        servidor.server_close()
        cliente.loop_stop()
        cliente.disconnect()
        if cliente_aio is not None:
            cliente_aio.loop_stop()
            cliente_aio.disconnect()
        db.cerrar()
        logging.info("Puente detenido")


if __name__ == "__main__":
    main()
