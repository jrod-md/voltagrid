# Arquitectura de VoltaGrid

Este documento describe cómo está organizado el sistema, cómo se programan los eventos en el Pico y por qué se tomaron las decisiones de diseño que aparecen en el contrato.

## Capas y responsabilidades

| Capa | Responsabilidad | Archivos |
|---|---|---|
| Dispositivo | Leer sensores, decidir el reparto, accionar relés, LED, buzzer y LCD, publicar MQTT y guardar en buffer si no hay red | `wokwi/main.py`, `wokwi/logica.py`, `wokwi/sensores.py`, `wokwi/entradas.py`, `wokwi/actuadores.py`, `wokwi/lcd.py`, `wokwi/red.py`, `wokwi/simple.py`, `wokwi/buffer.py` |
| Transporte | Broker MQTT con TLS 8883, tópicos `voltagrid/est-01/...`, testamento LWT | EMQX Cloud |
| Puente | Suscribirse, validar, guardar, reenviar a Adafruit y empujar a la web; recibir comandos y publicarlos | `backend/puente.py`, `backend/validacion.py`, `backend/db.py`, `backend/adafruit.py`, `backend/api.py`, `backend/config.py` |
| Persistencia | SQLite con lecturas, eventos, comandos y sesiones; deduplicación por `(dispositivo, boot, seq)` | `sql/esquema.sql`, `backend/db.py` |
| Nube | Dashboard en tiempo real y feeds de comandos | Adafruit IO |
| Presentación | Panel web en vivo sin librerías, servido en `127.0.0.1:8080` | `web/index.html`, `web/estilos.css`, `web/app.js` |

## Componentes

```mermaid
flowchart LR
    subgraph Dispositivo[Dispositivo - Wokwi Pico W]
        Sensores[Sensores<br/>LDR, pot, DHT22]
        Entradas[Entradas IRQ<br/>botones, switch]
        Logica[logica.py<br/>reparto y estados]
        Actuadores[Actuadores<br/>reles, RGB, buzzer]
        LCD[LCD 16x2]
        Red[red.py + simple.py<br/>MQTT TLS]
        Buffer[buffer.py<br/>buffer.jsonl]
    end
    subgraph Transporte[Transporte]
        EMQX[EMQX Cloud<br/>TLS 8883]
    end
    subgraph Puente[Puente Python]
        PuentePy[puente.py]
        Validacion[validacion.py]
        DB[db.py]
        AIO[adafruit.py]
        API[api.py]
    end
    subgraph Persistencia[Persistencia]
        SQLite[(SQLite)]
    end
    subgraph Nube[Nube]
        Adafruit[Adafruit IO]
    end
    subgraph Presentacion[Presentacion]
        Web[Panel web]
    end
    Sensores --> Logica
    Entradas --> Logica
    Logica --> Actuadores
    Logica --> LCD
    Logica --> Red
    Red -->|MQTT| EMQX
    Red -.->|sin red| Buffer
    EMQX --> PuentePy
    PuentePy --> Validacion
    Validacion --> DB
    DB --> SQLite
    Validacion --> AIO
    AIO --> Adafruit
    Validacion --> API
    API --> Web
    Adafruit -.->|comandos| AIO
    Web -.->|comandos| API
    API -.->|MQTT cmd| EMQX
    EMQX -.->|MQTT cmd| Red
```

## Programación orientada a eventos en el Pico

El firmware sigue una regla simple: **las interrupciones solo anotan qué pasó; el bucle principal decide qué hacer**. Los handlers de interrupción no tocan relés, LCD ni red, porque dentro de una interrupción no se debe bloquear ni hacer entrada/salida.

### Secuencia de un botón

```mermaid
sequenceDiagram
    participant Btn as Boton (IRQ)
    participant Cola as Cola de eventos
    participant Loop as Bucle principal
    participant Log as logica.alternar_bahia
    participant Act as Actuadores / LCD
    participant MQTT as MQTT o buffer
    Btn->>Cola: anota ("A", ticks_ms)
    Loop->>Cola: tomar()
    Cola-->>Loop: [("A", t)]
    Loop->>Log: alternar_bahia("A")
    Log-->>Loop: eventos (conectado / desconectado)
    Loop->>Act: reles, RGB, buzzer, LCD
    Loop->>MQTT: emitir(evento)
```

### Secuencia del Timer

```mermaid
sequenceDiagram
    participant Timer as Timer 1 s
    participant Flag as Bandera tick
    participant Loop as Bucle principal
    participant Sens as Sensores
    participant Log as logica.paso
    participant Act as Actuadores / LCD
    Timer->>Flag: tick = True
    Loop->>Flag: tomar_tick()
    Flag-->>Loop: True
    Loop->>Sens: leer()
    Sens-->>Loop: solar, edificio, temp, hum
    Loop->>Log: paso(solar, edificio, temp, hum, dt_s)
    Log-->>Loop: eventos
    Loop->>Act: aplicar estado y LCD
```

### Por qué los handlers solo anotan

- Una interrupción debe durar microsegundos: si el handler hace E/S (I2C del LCD, PWM del buzzer, red) puede perder otros eventos o bloquear el sistema.
- El antirrebote (250 ms en botones, 100 ms en el switch) se resuelve en el mismo handler: compara con el último instante anotado y, si es un rebote, no anota nada.
- Toda la lógica de decisión vive en `logica.py`, que es puro Python y corre igual en CPython y MicroPython. Eso permite probarla con pytest y reutilizarla en el simulador.

## Máquina de estados de la estación

```mermaid
stateDiagram-v2
    [*] --> NORMAL
    NORMAL --> LIMITADO: temp >= 45 C o algun carro recibe menos que su tope
    LIMITADO --> NORMAL: temp < 45 C y todos reciben su tope
    NORMAL --> FALLA: temp >= 60 C
    LIMITADO --> FALLA: temp >= 60 C
    FALLA --> NORMAL: temp < 50 C (histéresis)
    NORMAL --> EMERGENCIA: boton rojo
    LIMITADO --> EMERGENCIA: boton rojo
    FALLA --> EMERGENCIA: boton rojo
    EMERGENCIA --> NORMAL: comando reset o boton rojo sostenido 5 s
```

En `EMERGENCIA` y `FALLA` todos los relés se abren y nadie carga. La prioridad es EMERGENCIA > FALLA > LIMITADO > NORMAL.

## Algoritmo de reparto

El reparto se calcula en `logica.repartir` y sigue cuatro pasos:

1. Calcular la energía disponible. En modo `normal`: `disponible = max(0, limite - edificio) + solar`. En modo `solar`: `disponible = solar`.
2. Calcular el tope de cada bahía: `min(tope_cargador, acepta(soc))`, donde `tope_cargador` baja al 50 % si la temperatura es ≥ 45 °C.
3. Llenado por niveles: se reparte por igual entre las bahías activas; quien llega a su tope se queda ahí y el sobrante se reparte entre el resto.
4. Si alguna bahía recibe menos de `CARGA_MIN_KW` (1.4 kW), se saca del reparto a la conectada más tarde (queda en 0, estado ESPERANDO) y se repite. Nunca se asigna más que `disponible` en total.

### Ejemplo numérico

Con límite de red 11.0 kW, edificio 3.0 kW y solar 4.0 kW:

- Disponible = `max(0, 11.0 - 3.0) + 4.0 = 12.0 kW`.
- Dos carros conectados, ambos con tope 7.4 kW: cada uno recibe 6.0 kW (12.0 / 2).
- Si el disponible bajara a 2.0 kW, el reparto por igual daría 1.0 kW a cada uno, por debajo del mínimo de 1.4 kW. Entonces se saca al conectado más tarde y solo el primero carga con 2.0 kW; el segundo queda en ESPERANDO.

## Decisiones de diseño

- **SQLite**: es una base de datos embebida, sin servidor, que cabe en el mismo equipo del puente. Permite consultas de históricos con SQL estándar y no requiere instalar nada extra.
- **EMQX + puente en vez de conectar el Pico directo a Adafruit**: Adafruit IO limita a 30 datos/min en el plan gratis, y el Pico no puede guardar histórico ni validar mensajes. El puente agrega base de datos, validación, cola con cupo y panel web, y deja al Pico solo con la tarea de control.
- **SSE en la web**: el panel solo necesita recibir datos del servidor, no enviarlos por el mismo canal. SSE es más simple que WebSocket, funciona sobre HTTP normal y no requiere librerías en el navegador.
