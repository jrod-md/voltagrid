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

Panel web local: potencia disponible, estado de cada bahía, control del límite y modo solar, registro e histórico:

![Panel web de VoltaGrid](capturas/05_panel_web.png)

Base de datos SQLite en vivo (`/bd`), de solo lectura: tablas, filas nuevas resaltadas, estructura y consultas SELECT:

![Base de datos en vivo](capturas/06_base_de_datos_en_vivo.png)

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
| Sensor (IRQ) | `wokwi-pushbutton` rojo | GP12 | Paro de emergencia; sostenido 5 s en una segunda pulsación, lo libera (sirve sin internet) |
| Sensor (IRQ) | `wokwi-slide-switch` | GP9 | Enlace de red: derecha = con internet, izquierda = simula caída |
| Actuador | `wokwi-relay-module` | GP16 | Contactor bahía A |
| Actuador | `wokwi-relay-module` | GP17 | Contactor bahía B |
| Actuador | `wokwi-rgb-led` (cátodo común) | GP18 R, GP19 G, GP20 B | Estado de la estación |
| Actuador | `wokwi-buzzer` | GP21 (PWM) | Alarmas y avisos |
| Actuador | `wokwi-lcd1602` con `pins: "i2c"` | GP4 SDA, GP5 SCL (I2C0, 0x27) | Panel local |

## Puesta en marcha

Todo el lado del servidor (puente MQTT, base SQLite y panel web) corre en Docker, así que no hace falta instalar Python ni dependencias. Solo se necesita [Docker Desktop](https://www.docker.com/products/docker-desktop/).

### Con internet (EMQX Cloud + Adafruit IO)

1. Clonar el repositorio.
2. Crear un archivo `.env` en la raíz con `EMQX_HOST`, `EMQX_PORT`, `EMQX_USUARIO`, `EMQX_CLAVE`, `AIO_USUARIO` y `AIO_CLAVE`.
3. Doble clic en `iniciar.cmd` (o `.\iniciar.ps1` en PowerShell). El script abre Docker Desktop si está apagado, construye la imagen, levanta el puente y abre el panel en http://127.0.0.1:8080.

### Sin internet

```powershell
.\iniciar.ps1 -Offline
```

Levanta además un broker MQTT local (`127.0.0.1:1883`) en lugar de EMQX y apaga el envío a Adafruit IO. No necesita `.env`.

Si tampoco se va a usar Wokwi, `-Simulador` agrega una estación virtual que publica datos con la misma `logica.py` del firmware:

```powershell
.\iniciar.ps1 -Offline -Simulador
```

### Otros comandos

| Comando | Qué hace |
|---|---|
| `.\iniciar.ps1 -Logs` | Muestra el registro del puente en vivo |
| `.\iniciar.ps1 -Detener` | Apaga todo; los datos quedan en `datos/voltagrid.db` |
| `.\iniciar.ps1 -SinNavegador` | No abre el panel (por defecto solo se abre si no estaba corriendo) |
| `docker compose up -d --build` | Lo mismo que `iniciar.ps1` en macOS o Linux |
| `docker compose -f compose.yml -f compose.offline.yml up -d --build` | Modo sin internet en macOS o Linux |

### Pico W en Wokwi (VS Code)

Wokwi corre dentro de VS Code con la extensión Wokwi for VS Code, así que no va en Docker. `iniciar.ps1` arma solo el firmware `wokwi/voltagrid.uf2`: MicroPython con todo el código de `wokwi/` ya instalado, igual que un Pico real ya grabado. Al arrancar la simulación el Pico corre `main.py` sin subir nada.

1. Solo con internet: copiar `wokwi/config.example.py` a `wokwi/config.py` y completar los datos de EMQX. Sin internet no hace falta: el firmware apunta al broker de Docker por `host.wokwi.internal`.
2. Correr `iniciar.cmd` (o `iniciar.ps1 -Offline`). El firmware se arma para el modo elegido.
3. En VS Code: `Wokwi: Select Config File` → `wokwi/wokwi.toml` (solo la primera vez) y luego `Wokwi: Start Simulator`. La consola del Pico se ve en la terminal *Wokwi Terminal*.

Al cambiar de modo hay que cerrar la pestaña *Wokwi Simulator* y volver a darle `Wokwi: Start Simulator` para que cargue el firmware nuevo.

Para probar cambios de código sin reiniciar la simulación, `python herramientas/cargar_wokwi.py [--local]` sube los archivos con mpremote (opcional).

### Simular una caída de internet

El switch del circuito es el enlace de red. A la izquierda el Pico apaga el WiFi: la estación sigue controlando la carga y guarda cada lectura en `buffer.jsonl` con su hora original. A la derecha vuelve a conectar (tarda unos segundos) y reenvía todo lo guardado; en la base esas filas quedan con `reenviado = 1`.

### Si Wokwi falla

| Síntoma | Solución |
|---|---|
| El simulador arranca pero la terminal queda vacía | Falta `wokwi/voltagrid.uf2`. Correr `iniciar.cmd` (lo arma) y volver a arrancar la simulación. |
| El Pico no llega al panel | El firmware es del otro modo. Correr `iniciar` en el modo que se quiere, cerrar la pestaña *Wokwi Simulator* y volver a arrancarla. |
| `No se pudo conectar al Pico en localhost:4000` (solo `cargar_wokwi.py`) | Wokwi dejó el puerto trabado. Cerrar la pestaña *Wokwi Simulator* y volver a correr `Wokwi: Start Simulator`. |
| `Error loading webview ... Could not register service worker` | Error de VS Code. Cerrar todas las ventanas de VS Code y volver a abrir el proyecto. |
| Se cambió de red (por ejemplo, a un hotspot) y el Pico de Wokwi no conecta | Cerrar todas las ventanas de VS Code y volver a abrir el proyecto. Conviene conectarse a la red antes de abrir VS Code. |
| La terminal muestra un circuito o programa viejo | Hay otro `wokwi.toml` seleccionado. `Wokwi: Select Config File` → `wokwi/wokwi.toml`. |
| Nada de lo anterior funciona el día de la exposición | `.\iniciar.ps1 -Offline -Simulador` levanta una estación virtual con la misma lógica del firmware. |

## Pruebas

Requieren Python 3.11 o superior en la máquina:

```powershell
pip install -r requirements-dev.txt
pytest
ruff check .
```

La suite tiene 127 pruebas que cubren lógica, botón de paro, buffer, validación, base de datos, Adafruit, API, puente y el firmware armado para Wokwi.

Prueba de punta a punta con Docker (broker, puente y estación simulada, con una caída de red y un reinicio del puente). Corre aparte en los puertos 18080 y 11883 con una base temporal, así que no toca la instancia en uso:

```powershell
python herramientas/prueba_e2e.py
```

Con VoltaGrid corriendo con internet, esto compara cada feed de Adafruit IO con lo guardado en la base; `--comando` prueba además un comando desde Adafruit hasta el Pico:

```powershell
docker compose exec puente python herramientas/verificar_adafruit.py --comando
```

GitHub Actions corre el lint, las pruebas y la prueba de punta a punta en cada push y pull request (`.github/workflows/pruebas.yml`).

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
