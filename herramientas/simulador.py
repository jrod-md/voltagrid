"""Estación VoltaGrid virtual para pruebas sin Wokwi.

Publica por MQTT exactamente como el Pico W (contrato, sección 5) reutilizando
la lógica real del firmware (`wokwi/logica.py`). Sirve para probar el puente y
la web sin hardware y como respaldo de la demo.
"""

import argparse
import json
import math
import os
import random
import sys
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "wokwi"))

import logica  # noqa: E402  (necesita el sys.path de arriba)


def _bool(texto):
    """Convierte '1'/'true'/'si' en True."""
    return str(texto).strip().lower() in ("1", "true", "si", "sí", "yes", "on")


def _parsear_corte(texto):
    """Convierte 'INICIO:FIN' en (inicio, fin) o None."""
    if not texto:
        return None
    partes = texto.split(":")
    if len(partes) != 2:
        raise SystemExit("--corte debe ser INICIO:FIN, por ejemplo 60:90") from None
    try:
        inicio = float(partes[0])
        fin = float(partes[1])
    except ValueError:
        raise SystemExit("--corte debe ser INICIO:FIN, por ejemplo 60:90") from None
    if fin <= inicio:
        raise SystemExit("--corte: FIN debe ser mayor que INICIO")
    return (inicio, fin)


def _argumentos():
    """Lee la línea de comandos (valores por defecto del entorno)."""
    parser = argparse.ArgumentParser(
        description="Estación VoltaGrid virtual: publica como el Pico W sin Wokwi."
    )
    parser.add_argument("--host", default=os.environ.get("EMQX_HOST", ""))
    parser.add_argument("--port", type=int, default=int(os.environ.get("EMQX_PORT", "8883")))
    parser.add_argument("--usuario", default=os.environ.get("EMQX_USUARIO", ""))
    parser.add_argument("--clave", default=os.environ.get("EMQX_CLAVE", ""))
    parser.add_argument(
        "--tls",
        dest="tls",
        action="store_true",
        default=_bool(os.environ.get("EMQX_TLS", "1")),
    )
    parser.add_argument("--sin-tls", dest="tls", action="store_false")
    parser.add_argument(
        "--local",
        action="store_true",
        help="atajo: 127.0.0.1:1883 sin TLS ni usuario",
    )
    parser.add_argument("--dispositivo", default=os.environ.get("DISPOSITIVO", "est-01"))
    parser.add_argument("--prefijo-base", default=os.environ.get("PREFIJO_BASE", "voltagrid"))
    parser.add_argument("--corte", default=None, help="INICIO:FIN segundos de caída simulada")
    parser.add_argument("--duracion", type=int, default=0, help="segundos a simular (0 = infinito)")
    args = parser.parse_args()
    if args.local:
        args.host = "127.0.0.1"
        args.port = 1883
        args.tls = False
        args.usuario = ""
    return args


class Simulador:
    """Estación virtual que publica como el Pico W."""

    def __init__(self, args):
        self.args = args
        self.prefijo = args.prefijo_base + "/" + args.dispositivo + "/"
        self.estacion = logica.Estacion()
        self.boot = "%08x" % random.getrandbits(32)
        self.seq = 0
        self.lock = threading.Lock()
        self.corte = _parsear_corte(args.corte)
        self.caido = False
        self.pendientes = []
        self.edificio = 3.0
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id="{}-sim-{:04x}".format(args.dispositivo, random.getrandbits(16)),
        )
        if args.usuario:
            self.client.username_pw_set(args.usuario, args.clave)
        if args.tls:
            self.client.tls_set()
        self.client.will_set(self.prefijo + "estado", '{"online":false}', qos=1, retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

    def _sobre(self):
        """Sobre común a todos los mensajes (contrato, sección 5)."""
        with self.lock:
            self.seq += 1
            seq = self.seq
        return {
            "boot": self.boot,
            "seq": seq,
            "ts": time.time(),
            "sync": 1,
            "rep": 0,
        }

    def _publicar(self, topico, payload, qos):
        """Publica el mensaje o lo guarda si la red simulada está caída."""
        if self.caido:
            self.pendientes.append((topico, payload, qos))
            return
        self.client.publish(topico, json.dumps(payload, separators=(",", ":")), qos=qos)

    def emitir_evento(self, evento):
        """Publica un evento con el sobre común (qos 1)."""
        payload = self._sobre()
        for clave in evento:
            payload[clave] = evento[clave]
        self._publicar(self.prefijo + "eventos", payload, 1)
        print("evento", json.dumps(evento, ensure_ascii=False))

    def emitir_telemetria(self):
        """Publica la telemetría con el sobre común (qos 0)."""
        payload = self._sobre()
        with self.lock:
            datos = self.estacion.telemetria()
        for clave in datos:
            payload[clave] = datos[clave]
        self._publicar(self.prefijo + "telemetria", payload, 0)

    def _vaciar_pendientes(self):
        """Reenvía lo guardado durante la caída, en orden y con rep=1."""
        pendientes = self.pendientes
        self.pendientes = []
        for topico, payload, qos in pendientes:
            payload["rep"] = 1
            self.client.publish(topico, json.dumps(payload, separators=(",", ":")), qos=qos)

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        """Al conectar: suscribe a cmd y publica el estado retenido."""
        client.subscribe(self.prefijo + "cmd", qos=1)
        estado = {"online": True, "boot": self.boot, "ts": time.time()}
        client.publish(
            self.prefijo + "estado",
            json.dumps(estado, separators=(",", ":")),
            qos=1,
            retain=True,
        )

    def _on_message(self, client, userdata, msg):
        """Comando entrante: se aplica a la estación y se responde el ack."""
        if self.caido:
            return
        try:
            cmd = json.loads(msg.payload.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return
        with self.lock:
            ok, detalle, eventos = self.estacion.aplicar_comando(cmd)
        id_cmd = cmd.get("id") if isinstance(cmd, dict) else None
        ack = {"id": id_cmd, "ok": ok, "detalle": detalle, "ts": time.time()}
        client.publish(
            self.prefijo + "cmd/ack",
            json.dumps(ack, separators=(",", ":")),
            qos=1,
        )
        for evento in eventos:
            self.emitir_evento(evento)

    def _alternar(self, nombre):
        """Conecta/desconecta una bahía y emite sus eventos."""
        with self.lock:
            eventos = self.estacion.alternar_bahia(nombre)
        for evento in eventos:
            self.emitir_evento(evento)

    def _guion(self, t):
        """Guion de conexiones/desconexiones (ciclo de 240 s)."""
        ciclo = t % 240
        if ciclo == 3:
            self._alternar("A")
        elif ciclo == 15:
            self._alternar("B")
        elif ciclo == 120:
            self._alternar("A")
        elif ciclo == 135:
            self._alternar("A")
        elif ciclo == 200:
            self._alternar("B")
        elif ciclo == 215:
            self._alternar("B")

    def _sensores(self, t):
        """Lecturas simuladas del tick: (solar, edificio, temp, hum)."""
        base = logica.SOLAR_MAX_KW * (0.55 + 0.45 * math.sin(t / 90.0))
        if base < 0.0:
            base = 0.0
        solar = base + random.uniform(-0.2, 0.2)
        if solar < 0.0:
            solar = 0.0
        if solar > logica.SOLAR_MAX_KW:
            solar = logica.SOLAR_MAX_KW
        solar = round(solar, 1)
        self.edificio = round(self.edificio + random.uniform(-0.3, 0.3), 1)
        if self.edificio < 1.0:
            self.edificio = 1.0
        if self.edificio > 7.5:
            self.edificio = 7.5
        temp = 31.0 + 3.0 * math.sin(t / 120.0) + random.uniform(-0.3, 0.3)
        hum = 45.0 + random.uniform(-5.0, 5.0)
        return (solar, self.edificio, temp, hum)

    def _revisar_corte(self, t):
        """Entra o sale de la caída simulada según el reloj."""
        if not self.corte:
            return
        inicio, fin = self.corte
        if not self.caido and inicio <= t < fin:
            self.caido = True
            self.emitir_evento({"tipo": "red_caida"})
        elif self.caido and t >= fin:
            self.caido = False
            pendientes = len(self.pendientes)
            self.emitir_evento({"tipo": "red_restaurada", "pendientes": pendientes})
            self._vaciar_pendientes()

    def _consola(self, t):
        """Imprime una línea de estado en la consola."""
        with self.lock:
            est = self.estacion
            solar = est.solar
            edificio = est.edificio
            estado = est.estado
            soc_a = int(est.bahias["A"].soc)
            kw_a = est.bahias["A"].kw
            soc_b = int(est.bahias["B"].soc)
            kw_b = est.bahias["B"].kw
        linea = "t={:>4}s  sol {:.1f}  edif {:.1f}  A {}% {:.1f}kW  B {}% {:.1f}kW  {}".format(
            t, solar, edificio, soc_a, kw_a, soc_b, kw_b, estado
        )
        if self.caido:
            linea += "  [sin red]"
        print(linea)

    def _tick(self, t):
        """Un tick de 1 s: corte, guion, sensores, control y telemetría."""
        self._revisar_corte(t)
        self._guion(t)
        solar, edificio, temp, hum = self._sensores(t)
        with self.lock:
            eventos = self.estacion.paso(solar, edificio, temp, hum, 1)
        for evento in eventos:
            self.emitir_evento(evento)
        intervalo = 10 if self.caido else 5
        if t % intervalo == 0:
            self.emitir_telemetria()
        if t % 5 == 0:
            self._consola(t)

    def bucle(self):
        """Bucle principal: un tick por segundo hasta Ctrl+C o --duracion."""
        t = 0
        while True:
            arranque = time.time()
            self._tick(t)
            t += 1
            if self.args.duracion and t >= self.args.duracion:
                break
            espera = 1.0 - (time.time() - arranque)
            if espera > 0.0:
                time.sleep(espera)

    def detener(self):
        """Publica el estado offline y cierra la conexión."""
        estado = {"online": False}
        self.client.publish(
            self.prefijo + "estado",
            json.dumps(estado, separators=(",", ":")),
            qos=1,
            retain=True,
        )
        time.sleep(0.3)
        self.client.loop_stop()
        self.client.disconnect()
        print("Simulador detenido")


def main():
    """Punto de entrada del simulador."""
    load_dotenv(RAIZ / ".env", override=False)
    args = _argumentos()
    if not args.host:
        raise SystemExit("Falta --host (o EMQX_HOST en el .env); usa --local para el broker local")
    simulador = Simulador(args)
    simulador.client.connect(args.host, args.port, keepalive=60)
    simulador.client.loop_start()
    try:
        simulador.bucle()
    except KeyboardInterrupt:
        pass
    simulador.detener()


if __name__ == "__main__":
    main()
