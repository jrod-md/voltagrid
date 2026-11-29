# VoltaGrid — Estación de carga inteligente para vehículos eléctricos

Una microred con dos bahías de carga, panel solar y conexión a la red, controlada por un Raspberry Pi Pico W en Wokwi y supervisada desde la nube.

## Qué hace

- Reparte la energía disponible entre los carros conectados sin pasarse nunca del límite contratado con la red, priorizando la producción solar.
- Reacciona sola a la emergencia (botón rojo) y a la sobretemperatura del cargador (reduce al 50 % desde 45 °C y corta todo desde 60 °C).
- Sigue funcionando sin internet: guarda cada mensaje en un buffer local con su hora original y lo reenvía cuando vuelve el enlace.
- Se controla de forma remota desde Adafruit IO y desde un panel web local, con comandos como pausar una bahía, cambiar el límite de red o pasar a modo solo-solar.
- Guarda el histórico completo en SQLite: lecturas con marca de tiempo, eventos, comandos y consultas de históricos.

## Cómo cumple cada requisito del enunciado

| Requisito | Cómo se cumple | Dónde |
|---|---|---|
| ≥ 3 sensores | LDR (solar), potenciómetro (edificio), DHT22 (temperatura y humedad), más 3 botones y un switch como entradas con interrupción | `wokwi/sensores.py`, `wokwi/entradas.py` |
| ≥ 3 actuadores | 2 relés (contactores de bahía), LED RGB de estado, buzzer PWM y LCD 16x2 por I2C | `wokwi/actuadores.py`, `wokwi/lcd.py` |
| Python modular orientado a eventos | Interrupciones de hardware (botones y switch) que solo anotan en una cola, un Timer de 1 s que levanta una bandera y un bucle principal que decide | `wokwi/main.py`, `wokwi/entradas.py` |
| MQTT en el dispositivo (EMQX Cloud) | Cliente MQTT con TLS 8883, testamento LWT y QoS por tópico | `wokwi/red.py`, `wokwi/simple.py` |
| Base de datos con lecturas, eventos, comandos y consultas | SQLite con tablas `lecturas`, `eventos`, `comandos`, `sesiones` y consultas de históricos | `sql/esquema.sql`, `sql/consultas.sql`, `backend/db.py` |
| Plataforma en la nube con dashboard y comandos | Adafruit IO con 10 feeds, dashboard en tiempo real y comandos hacia el dispositivo | `backend/adafruit.py`, `docs/configuracion_cloud.md` |
| Almacenamiento local resiliente con marcas de tiempo | `buffer.jsonl` con escritura atómica, `ts` original y reenvío en lotes de 20 | `wokwi/buffer.py` |

## Capturas

Circuito en Wokwi con dos carros cargando (relés activos, LCD con el SOC y la potencia de cada bahía):

![Circuito con dos carros cargando](capturas/02_circuito_dos_carros.png)

Estado `LIMITADO`: la demanda llega al límite de la red y el LED pasa a amarillo:

![Circuito en estado LIMITADO](capturas/01_circuito_wokwi.png)

Circuito junto al firmware MicroPython:

![Circuito y código en Wokwi](capturas/03_circuito_y_codigo.png)

Feeds de Adafruit IO recibiendo datos del Pico a través del puente:

![Feeds de Adafruit IO](capturas/04_adafruit_feeds.png)

## Arquitectura

```mermaid
flowchart LR
    Pico[Wokwi Pico W<br/>firmware MicroPython] -->|MQTT TLS 8883| EMQX[EMQX Cloud<br/>broker MQTT]
    EMQX --> Puente[Puente Python<br/>backend/puente.py]
    Puente --> SQLite[(SQLite<br/>datos/voltagrid.db)]
    Puente --> AIO[Adafruit IO<br/>dashboard + feeds]
    Puente --> Web[Panel web<br/>127.0.0.1:8080]
    AIO -.->|comandos| Puente
    Web -.->|comandos| Puente
    Puente -.->|MQTT cmd| EMQX
    EMQX -.->|MQTT cmd| Pico
```

Más detalle en [docs/arquitectura.md](docs/arquitectura.md).

## Hardware

| Tipo | Pieza Wokwi | Pin | Significado |
|---|---|---|---|
| Sensor | `wokwi-photoresistor-sensor` (AO) | GP26 / ADC0 | Irradiancia → producción solar 0–6.0 kW |
| Sensor | `wokwi-potentiometer` (SIG) | GP27 / ADC1 | Consumo del edificio 0–8.0 kW |
| Sensor | `wokwi-dht22` (SDA) | GP15 | Temperatura del cargador (°C) y humedad |
| Sensor (IRQ) | `wokwi-pushbutton` verde | GP10 | Conectar/desconectar carro en bahía A (alterna) |
| Sensor (IRQ) | `wokwi-pushbutton` azul | GP11 | Conectar/desconectar carro en bahía B (alterna) |
| Sensor (IRQ) | `wokwi-pushbutton` rojo | GP12 | Paro de emergencia |
| Sensor (IRQ) | `wokwi-slide-switch` | GP9 | Enlace de red: derecha = con internet, izquierda = simula caída |
| Actuador | `wokwi-relay-module` | GP16 | Contactor bahía A |
| Actuador | `wokwi-relay-module` | GP17 | Contactor bahía B |
| Actuador | `wokwi-rgb-led` (cátodo común) | GP18 R, GP19 G, GP20 B | Estado de la estación |
| Actuador | `wokwi-buzzer` | GP21 (PWM) | Alarmas y avisos |
| Actuador | `wokwi-lcd1602` con `pins: "i2c"` | GP4 SDA, GP5 SCL (I2C0, 0x27) | Panel local |

## Puesta en marcha paso a paso (Windows PowerShell)

1. Clonar el repositorio y entrar a la carpeta.
2. Crear y activar el entorno virtual:

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements-dev.txt
   ```

3. Crear un archivo `.env` con `EMQX_HOST`, `EMQX_PORT`, `EMQX_USUARIO`, `EMQX_CLAVE`, `AIO_USUARIO` y `AIO_CLAVE`.
4. Copiar `wokwi/config.example.py` a `wokwi/config.py` y completar los datos del Pico.
5. Arrancar el puente:

   ```powershell
   python -m backend.puente
   ```

6. Abrir el panel web en http://127.0.0.1:8080.
7. Simular el Pico con la extensión Wokwi for VS Code:
   1. Descargar el firmware `RPI_PICO_W-20260824-v1.29.0.uf2` del repositorio [wokwi/wokwi-vscode-micropython](https://github.com/wokwi/wokwi-vscode-micropython) y dejarlo en `wokwi/`.
   2. En VS Code, `Wokwi: Select Config File` → `wokwi/wokwi.toml`, y luego `Wokwi: Start Simulator`. La pestaña del simulador debe quedar visible.
   3. Subir el firmware y arrancarlo (queda conectado mostrando la consola del Pico):

      ```powershell
      pip install mpremote
      python herramientas/cargar_wokwi.py
      ```

   Al detener o reiniciar la simulación se borran los archivos del Pico, así que hay que volver a correr el paso 3.

## Probar sin Wokwi ni internet

En tres terminales:

```powershell
python herramientas/broker_local.py
```

```powershell
$env:EMQX_HOST="127.0.0.1"; $env:EMQX_PORT="1883"; $env:EMQX_TLS="0"; python -m backend.puente
```

```powershell
python herramientas/simulador.py --local --corte 60:90
```

El simulador usa la misma `logica.py` que el firmware, así que las reglas de reparto y los estados son idénticos.

## Pruebas

```powershell
pytest
ruff check .
```

La suite tiene 91 pruebas que cubren lógica, buffer, validación, base de datos, Adafruit, API y puente.

## Seguridad

- Los secretos viven solo en `.env` y en `wokwi/config.py`, ambos ignorados por git.
- El puente usa TLS hacia EMQX y hacia Adafruit IO.
- La web escucha solo en `127.0.0.1`.
- Todo mensaje entrante se valida antes de guardarse o reenviarse.
- Los comandos se aceptan contra una lista blanca de nombres y rangos.

## Limitaciones honestas

- Las potencias y la batería son **simuladas** a partir de los sensores de Wokwi. La escala es 1 s real = 2 min de carga simulados.
- Wokwi simula el WiFi (red `Wokwi-GUEST`): no hay radio real; la hora sí se sincroniza por NTP.
- El plan gratis de Adafruit IO permite 30 datos/min, por eso la telemetría hacia Adafruit va cada 20 s.
- El panel web es local (127.0.0.1), no está publicado en internet.

## Dependencias

En `requirements.txt`:

- `paho-mqtt`: cliente MQTT del puente.
- `python-dotenv`: lectura del archivo `.env`.

En `requirements-dev.txt` (además de las anteriores):

- `pytest`: pruebas automatizadas.
- `ruff`: linter y formateador.
- `amqtt`: broker MQTT local solo para pruebas (`herramientas/broker_local.py`).

## Equipo

Desarrollo de Software VIII — Universidad Tecnológica de Panamá.

- Alexander Aguilar
- Jhezrrel Delgado
- Rachel Mejía
- Rubén Spagniolo
- José Rodríguez
