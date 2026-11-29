# Flujo de datos de VoltaGrid

Este documento describe cómo viajan los datos entre el Pico, el broker, el puente, la base de datos, Adafruit IO y la web, y qué pasa cuando se cae la red.

## Telemetría

```mermaid
sequenceDiagram
    participant Pico as Pico W
    participant EMQX as EMQX Cloud
    participant Puente as Puente Python
    participant DB as SQLite
    participant Web as Panel web (SSE)
    participant AIO as Adafruit IO
    Pico->>EMQX: telemetria (QoS 0)
    EMQX->>Puente: telemetria
    Puente->>Puente: validar
    Puente->>DB: INSERT lecturas
    Puente->>Web: evento SSE
    Note over Puente,AIO: cada 20 s, 7 datos
    Puente->>AIO: solar-kw, edificio-kw, carga-total-kw, bahia-a-soc, bahia-b-soc, temperatura, estado
```

## Comando desde Adafruit IO

```mermaid
sequenceDiagram
    participant Dash as Dashboard Adafruit
    participant Feed as Feed comandos
    participant Puente as Puente Python
    participant EMQX as EMQX Cloud
    participant Pico as Pico W
    participant DB as SQLite
    participant Web as Panel web
    Dash->>Feed: pausar_A
    Feed->>Puente: valor del feed
    Puente->>DB: INSERT comandos (origen=adafruit)
    Puente->>EMQX: cmd (QoS 1)
    EMQX->>Pico: cmd
    Pico->>Pico: aplicar comando
    Pico->>EMQX: cmd/ack (QoS 1)
    EMQX->>Puente: cmd/ack
    Puente->>DB: UPDATE comandos (estado, ts_ack)
    Puente->>Web: evento SSE
```

## Caída de red y reenvío

```mermaid
sequenceDiagram
    participant Switch as Switch de red
    participant Pico as Pico W
    participant Buffer as buffer.jsonl
    participant EMQX as EMQX Cloud
    participant Puente as Puente Python
    participant Web as Panel web
    Switch->>Pico: RED_OFF (IRQ)
    Pico->>Pico: red.cortar() sin DISCONNECT
    EMQX->>Puente: LWT estado online:false
    Puente->>Web: banner sin conexion
    Pico->>Buffer: guardar telemetria y eventos con ts original
    Note over Pico,Buffer: cada 10 s la telemetria, eventos siempre
    Switch->>Pico: RED_ON (IRQ)
    Pico->>EMQX: red_restaurada (pendientes)
    loop lotes de 20
        Pico->>EMQX: mensajes con rep:1
        EMQX->>Puente: mensajes reenviados
        Puente->>Web: rellena el hueco del grafico
    end
```

## Tópicos MQTT

Prefijo `voltagrid/est-01/`. Todos los mensajes son JSON UTF-8, con `ts` en segundos epoch UTC (NTP), `seq` creciente por arranque y `boot` de 8 hex aleatorios por arranque.

| Tópico | Sentido | QoS | Retain |
|---|---|---|---|
| `voltagrid/est-01/telemetria` | Pico → nube | 0 | no |
| `voltagrid/est-01/eventos` | Pico → nube | 1 | no |
| `voltagrid/est-01/estado` | Pico → nube (y LWT) | 1 | sí |
| `voltagrid/est-01/cmd` | nube → Pico | 1 | no |
| `voltagrid/est-01/cmd/ack` | Pico → nube | 1 | no |

## Ejemplos de JSON

### telemetria

```json
{"boot":"a1b2c3d4","seq":42,"ts":1764450000,"sync":1,"rep":0,
 "sol":6.8,"edif":3.2,"lim":11.0,"disp":14.6,"total":11.1,"temp":31.5,"hum":40.0,
 "est":"LIMITADO","modo":"normal",
 "A":{"on":1,"soc":45.2,"kw":7.4,"st":"CARGANDO","kwh":3.10,"kws":2.05},
 "B":{"on":1,"soc":80.1,"kw":3.7,"st":"CARGANDO","kwh":9.80,"kws":4.40}}
```

`sync` = 1 si la hora vino de NTP. `rep` = 1 si el mensaje sale del buffer. `kwh` y `kws` son la energía total y solar de la sesión en curso de esa bahía (0 si está libre).

### eventos

```
{"boot":"a1b2c3d4","seq":43,"ts":1764450005,"sync":1,"rep":0,
 "tipo":"conectado","bahia":"A","soc_ini":22.5}
```

Tipos permitidos: `arranque`, `conectado`, `desconectado` (con `soc_ini`, `soc_fin`, `kwh`, `kwh_solar`, `min`), `carga_completa`, `emergencia`, `emergencia_liberada`, `falla`, `falla_liberada`, `red_caida`, `red_restaurada` (con `pendientes`), `comando` (con `cmd`, `ok`).

### estado

```
{"online":true,"boot":"a1b2c3d4","ts":1764450000}
```

Al conectar se publica retenido con `online:true`. El testamento LWT publica `{"online":false}` si el Pico se desconecta sin avisar.

### cmd

```
{"id":"c-1764450000-7","cmd":"pausar","bahia":"A"}
```

Comandos válidos: `pausar`/`reanudar` (con `bahia`), `limite` (con `valor` 3–22), `modo` (con `valor` `normal` o `solar`), `reset`, `ping`.

### cmd/ack

```
{"id":"c-1764450000-7","ok":true,"detalle":"Bahía A pausada","ts":1764450001}
```

Comando desconocido o inválido responde con `ok:false`.

## Deduplicación y ts efectivo

- El puente identifica cada mensaje por la terna `(dispositivo, boot, seq)`. Si ya existe en la base de datos, el mensaje se ignora.
- Esto permite que el reenvío desde el buffer sea seguro: aunque un mensaje se publique dos veces, solo se guarda una vez.
- El `ts` efectivo es el que el Pico tomó al momento de la lectura, no el de la recepción. Por eso, cuando un mensaje sale del buffer con `rep:1`, la base de datos guarda la hora original y el retraso se puede calcular con `ts_recibido - ts`.
- La consulta 7 de `sql/consultas.sql` muestra justamente ese retraso para las lecturas reenviadas.
