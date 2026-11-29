"""Broker MQTT local para pruebas sin internet (solo para desarrollo).

Levanta un broker amqtt en 127.0.0.1:1883 sin TLS y con conexiones anónimas.
BROKER_BIND cambia la dirección (en Docker se usa 0.0.0.0:1883).
No usar en producción: es únicamente para probar el puente y el simulador en
local sin depender de EMQX Cloud.
"""

import asyncio
import os

from amqtt.broker import Broker

BIND = os.environ.get("BROKER_BIND", "127.0.0.1:1883")

CONFIG = {
    "listeners": {"default": {"type": "tcp", "bind": BIND}},
    "plugins": {"amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}},
}


async def main():
    """Arranca el broker y espera hasta Ctrl+C."""
    try:
        broker = Broker(CONFIG)
        await broker.start()
    except Exception as error:
        raise SystemExit(
            "No se pudo arrancar el broker local: revisa la configuración de "
            "plugins de amqtt ({}: {})".format(type(error).__name__, error)
        ) from error
    print("Broker local en {} (Ctrl+C para salir)".format(BIND), flush=True)
    await asyncio.Event().wait()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Broker detenido")
