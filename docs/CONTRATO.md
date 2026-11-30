# VoltaGrid — contrato del sistema

Escenario 5 del enunciado: **microred eléctrica e infraestructura de carga para vehículos eléctricos**.
Una estación con 2 bahías de carga, un panel solar y conexión a la red. El Pico W reparte la energía
disponible entre los carros conectados sin pasarse nunca del límite de la red, priorizando la solar.

Este documento es la fuente de verdad: nombres, pines, tópicos, JSON, reglas y tablas.
Todo valor "kW" o "kWh" es **simulado** a partir de los sensores de Wokwi (se dice así en la exposición).

## 1. Hardware (Wokwi, Raspberry Pi Pico W, MicroPython 1.28)

| Tipo | Pieza Wokwi | Pin | Significado |
|---|---|---|---|
| Sensor | `wokwi-photoresistor-sensor` (AO) | GP26 / ADC0 | Irradiancia → producción solar 0–`SOLAR_MAX_KW` |
| Sensor | `wokwi-potentiometer` (SIG) | GP27 / ADC1 | Consumo del edificio 0–`EDIFICIO_MAX_KW` |
| Sensor | `wokwi-dht22` (SDA) | GP15 | Temperatura del cargador (°C) y humedad |
| Sensor (IRQ) | `wokwi-pushbutton` verde | GP10 | Conectar/desconectar carro en bahía A (alterna) |
| Sensor (IRQ) | `wokwi-pushbutton` azul | GP11 | Conectar/desconectar carro en bahía B (alterna) |
| Sensor (IRQ) | `wokwi-pushbutton` rojo | GP12 | Paro de emergencia; sostenido 5 s en una segunda pulsación, lo libera |
| Sensor (IRQ) | `wokwi-slide-switch` | GP9 | Enlace de red: derecha = con internet, izquierda = simula caída |
| Actuador | `wokwi-relay-module` | GP16 | Contactor bahía A |
| Actuador | `wokwi-relay-module` | GP17 | Contactor bahía B |
| Actuador | `wokwi-rgb-led` (cátodo común) | GP18 R, GP19 G, GP20 B | Estado de la estación |
| Actuador | `wokwi-buzzer` | GP21 (PWM) | Alarmas y avisos |
| Actuador | `wokwi-lcd1602` con `pins: "i2c"` | GP4 SDA, GP5 SCL (I2C0, 0x27) | Panel local |

Botones: a GND, `Pin.PULL_UP`, `IRQ_FALLING`, antirrebote 250 ms. Switch: `IRQ_FALLING | IRQ_RISING`, antirrebote 100 ms.

## 2. Programación orientada a eventos (firmware)

- **Interrupciones** (botones, switch): el handler **solo anota** `(tipo, ticks_ms)` en una cola. No toca relés, LCD ni red.
- **Timer periódico** de `TICK_MS` = 1000 ms: solo levanta una bandera `tick`.
- **Bucle principal**: vacía la cola de eventos, y en cada `tick` lee sensores → `logica` decide → actuadores → LCD.
  Cada `TELEMETRIA_S` = 5 s publica telemetría (o la guarda en el buffer si no hay red).
- Frase para la exposición: *"las interrupciones solo anotan qué pasó; el bucle principal decide qué hacer"*.

## 3. Modelo de energía (`wokwi/logica.py`, puro, corre en CPython y MicroPython)

Constantes (en `logica.py`, valores por defecto):

| Constante | Valor | Qué es |
|---|---|---|
| `SOLAR_MAX_KW` | 6.0 | Panel solar a pleno sol |
| `EDIFICIO_MAX_KW` | 8.0 | Consumo máximo del edificio |
| `LIMITE_RED_KW` | 11.0 | Contrato con la red (cambiable por comando, 3–22) |
| `CARGADOR_MAX_KW` | 7.4 | Máximo por bahía (32 A monofásico) |
| `CARGA_MIN_KW` | 1.4 | Mínimo para que un carro acepte carga (6 A) |
| `BATERIA_KWH` | 60.0 | Batería de cada carro |
| `ACELERACION` | 120 | 1 s real = 2 min simulados (para que se vea cargar en la demo) |
| `TEMP_REDUCIR_C` | 45.0 | Desde aquí cada bahía baja al 50 % |
| `TEMP_FALLA_C` | 60.0 | Desde aquí se corta todo (FALLA) |
| `TEMP_REARME_C` | 50.0 | La FALLA se libera sola al bajar de aquí (histéresis) |

**Energía disponible**
- modo `normal`: `disponible = max(0, limite - edificio) + solar`
- modo `solar`: `disponible = solar`

**Aceptación del carro** (como un carro real, carga más lento al final):
`acepta(soc) = CARGADOR_MAX_KW` si `soc < 80`; si no `max(CARGA_MIN_KW, CARGADOR_MAX_KW * (100 - soc) / 20)`; y 0 si `soc >= 100`.

**Tope por bahía** = `min(tope_cargador, acepta(soc))`, donde `tope_cargador = CARGADOR_MAX_KW * 0.5` si `temp >= TEMP_REDUCIR_C`.

**Reparto** (`repartir`): solo entre bahías con carro, no pausadas y `soc < 100`.
1. Llenado por niveles: se reparte por igual; quien llega a su tope se queda ahí y el sobrante se reparte entre el resto.
2. Si alguna recibe menos de `CARGA_MIN_KW`, se saca del reparto a la **conectada más tarde** (queda en 0, estado ESPERANDO) y se repite.
3. Nunca se asigna más que `disponible` en total. Resultado redondeado a 0.1 kW.

**Simulación de batería** (por tick de `dt_s` segundos reales):
`kwh = kw * dt_s * ACELERACION / 3600`, `soc += kwh / BATERIA_KWH * 100` (tope 100).
Fracción solar del tick: `min(1, solar / total_asignado)` si `total_asignado > 0`. Se acumula `kwh_solar` de la sesión.

## 4. Estados

**Estación** (prioridad de arriba hacia abajo):

| Estado | Cuándo | Se libera | RGB | Buzzer |
|---|---|---|---|---|
| `EMERGENCIA` | botón rojo | con comando `reset`, o soltando el botón rojo y volviéndolo a sostener 5 s | rojo parpadeando | sirena (alterna 1800/900 Hz) |
| `FALLA` | `temp >= 60` | sola cuando `temp < 50` | rojo fijo | 3 pitidos cada 2 s |
| `LIMITADO` | `temp >= 45` o algún carro recibe menos que su tope | sola | ámbar | — |
| `NORMAL` | resto | — | verde si carga alguien, azul si nadie | — |

En `EMERGENCIA` y `FALLA` todos los relés se abren y nadie carga.

**Bahía**: `LIBRE` (sin carro), `CARGANDO` (kw > 0), `ESPERANDO` (conectado, 0 kW por falta de energía),
`PAUSADA` (comando), `COMPLETA` (soc ≥ 100), `DETENIDA` (estación en EMERGENCIA/FALLA).

Al conectar un carro: `soc` inicial aleatorio 15–40 %, nueva sesión. Al desconectar: evento con el resumen de la sesión.
Pitido corto (2000 Hz, 80 ms) al conectar/desconectar.

**LCD 16x2** (alterna página cada 3 s):
- Página 1: `A 45% 7.4kW` / `B 80% 3.7kW` (o `A libre`, `B pausa`, `A espera`, `A lleno`).
- Página 2: `Sol6.8 Edif3.2` / estado (`NORMAL`, `LIMITADO`, `FALLA 61C`, `EMERGENCIA`) + `*` si sin red.

## 5. MQTT (EMQX Cloud, TLS 8883)

Prefijo `voltagrid/est-01/`. Todos los mensajes JSON UTF-8, `ts` en segundos epoch UTC (NTP), `seq` creciente por arranque, `boot` = 8 hex aleatorios por arranque.

| Tópico | Sentido | QoS | Retain |
|---|---|---|---|
| `voltagrid/est-01/telemetria` | Pico → nube | 0 | no |
| `voltagrid/est-01/eventos` | Pico → nube | 1 | no |
| `voltagrid/est-01/estado` | Pico → nube (y LWT) | 1 | sí |
| `voltagrid/est-01/cmd` | nube → Pico | 1 | no |
| `voltagrid/est-01/cmd/ack` | Pico → nube | 1 | no |

**telemetria**
```json
{"boot":"a1b2c3d4","seq":42,"ts":1764450000,"sync":1,"rep":0,
 "sol":6.8,"edif":3.2,"lim":11.0,"disp":14.6,"total":11.1,"temp":31.5,"hum":40.0,
 "est":"LIMITADO","modo":"normal",
 "A":{"on":1,"soc":45.2,"kw":7.4,"st":"CARGANDO","kwh":3.10,"kws":2.05},
 "B":{"on":1,"soc":80.1,"kw":3.7,"st":"CARGANDO","kwh":9.80,"kws":4.40}}
```
`sync` = 1 si la hora vino de NTP. `rep` = 1 si el mensaje sale del buffer (se reenvía tras una caída).
`kwh`/`kws` = energía total/solar de la sesión en curso de esa bahía (0 si libre).

**eventos** — `{"boot","seq","ts","sync","rep","tipo","bahia"?, ...extra}`. Tipos permitidos:
`arranque`, `conectado`, `desconectado` (extra: `soc_ini`, `soc_fin`, `kwh`, `kwh_solar`, `min` = minutos simulados),
`carga_completa`, `emergencia`, `emergencia_liberada`, `falla`, `falla_liberada`,
`red_caida`, `red_restaurada` (extra: `pendientes`), `comando` (extra: `cmd`, `ok`).

**estado** (retenido) — `{"online":true,"boot":"...","ts":...}` al conectar; LWT `{"online":false}`.

**cmd** — `{"id":"c-1764450000-7","cmd":"<nombre>", ...}`:

| cmd | campos | efecto |
|---|---|---|
| `pausar` / `reanudar` | `bahia`: `"A"`/`"B"` | pausa o reanuda esa bahía |
| `limite` | `valor`: 3–22 | nuevo límite de red (kW) |
| `modo` | `valor`: `"normal"`/`"solar"` | modo solo-solar |
| `reset` | — | libera EMERGENCIA |
| `ping` | — | responde ok |

**cmd/ack** — `{"id":"...","ok":true,"detalle":"Bahía A pausada","ts":...}`. Comando desconocido o inválido → `ok:false`.

## 6. Resiliencia local (`wokwi/buffer.py`)

- Sin red (switch a la izquierda, WiFi o broker caído): cada mensaje que no se pudo publicar se guarda en `buffer.jsonl`
  como `{"t":"telemetria"|"eventos","p":{...}}` por línea, **con el `ts` tomado al momento de la lectura**.
- Sin red la telemetría se guarda cada `BUFFER_TELEMETRIA_S` = 10 s (eventos siempre).
- Tope `BUFFER_MAX` = 300 líneas: al pasarse se descartan las más viejas.
- Toda reescritura es atómica: se escribe `buffer.tmp` y luego `os.rename` sobre `buffer.jsonl`.
- Al volver la red: se publica `red_restaurada` y se vacía el buffer de a `LOTE_REENVIO` = 20 mensajes por vuelta
  del bucle (para no frenar el control), con `rep:1`.
- El archivo se lee línea por línea (nunca entero en RAM).

## 7. Puente y base de datos (`backend/`, CPython 3.11+)

- Se suscribe a `voltagrid/+/telemetria|eventos|estado|cmd/ack` en EMQX.
- Valida, guarda en **SQLite** (`datos/voltagrid.db`), reenvía a **Adafruit IO** y empuja en vivo a la web (SSE).
- Recibe comandos desde Adafruit IO y desde la web, los publica en `cmd` y los registra en la tabla `comandos`.
- Sirve la web y una API JSON en `http://127.0.0.1:8080`.

Tablas: `lecturas`, `eventos`, `comandos`, `sesiones` (ver `sql/esquema.sql`). Duplicados (mismo `dispositivo`,`boot`,`seq`) se ignoran.

## 8. Adafruit IO (cuenta del proyecto, plan gratis: 10 feeds, 30 datos/min)

| Feed (key) | Sentido | Contenido |
|---|---|---|
| `solar-kw` | → | producción solar |
| `edificio-kw` | → | consumo del edificio |
| `carga-total-kw` | → | potencia entregada a carros |
| `bahia-a-soc` | → | % batería A |
| `bahia-b-soc` | → | % batería B |
| `temperatura` | → | °C cargador |
| `estado` | → | NORMAL / LIMITADO / FALLA / EMERGENCIA |
| `eventos` | → | texto corto de cada evento |
| `comandos` | ← | `pausar_A`, `reanudar_A`, `pausar_B`, `reanudar_B`, `solar_on`, `solar_off`, `reset` |
| `limite-red` | ← | número 3–22 (slider) |

Telemetría a Adafruit cada 20 s (7 datos) y eventos al ocurrir; tope global 25 datos/min, contando las órdenes que llegan del dashboard (prioridad: controles, eventos, telemetría).

El puente mantiene el toggle y el slider iguales a la estación: si la telemetría no coincide con el último valor de `comandos` o `limite-red` (cambio hecho en el panel, reinicio del Pico, otro botón del mismo feed), publica el valor real. El eco de lo que publica el puente no se ejecuta como orden, y tras una orden de Adafruit espera 15 s antes de corregir.
