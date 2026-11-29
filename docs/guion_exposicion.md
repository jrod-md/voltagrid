# Guion de exposición

Exposición de 8 a 10 minutos para 5 personas, con demo en vivo. Cada persona habla en lenguaje simple, sin leer código, y muestra en pantalla lo que dice.

Equipo: Alexander Aguilar, Jhezrrel Delgado, Rachel Mejía, Rubén Spagniolo y José Rodríguez. El grupo asigna quién toma cada parte.

## Persona 1 — Problema y circuito

**Qué dice:**
- El problema es que una estación de carga no puede pasarse del límite contratado con la red, y al mismo tiempo quiere aprovechar la energía solar.
- Nuestro sistema tiene dos bahías, un panel solar y un consumo de edificio que también compite por la energía.
- Cada sensor tiene un papel: el LDR mide la luz y de ahí sacamos la producción solar; el potenciómetro simula el consumo del edificio; el DHT22 mide la temperatura del cargador.
- Los botones verde y azul conectan y desconectan carros; el rojo es el paro de emergencia; el switch simula la caída de internet.
- Los actuadores son dos relés para los contactores, un LED RGB de estado, un buzzer y un LCD que muestra el resumen local.

**Qué muestra:** el diagrama del circuito en Wokwi con cada pieza etiquetada.

**Preguntas probables:**
- ¿Por qué el LDR está invertido? Porque en Wokwi el módulo baja el voltaje con más luz; lo compensamos en el firmware.
- ¿Por qué dos relés y no uno? Porque cada bahía se controla por separado: una puede cargar y la otra estar pausada.

## Persona 2 — Firmware orientado a eventos

**Qué dice:**
- La frase que resume el firmware es: "las interrupciones solo anotan qué pasó; el bucle principal decide qué hacer".
- Los botones y el switch generan interrupciones que solo guardan un par (tipo, tiempo) en una cola.
- Un Timer de 1 segundo levanta una bandera; el bucle principal la lee y hace un tick de control.
- En cada tick se leen los sensores, la lógica decide el reparto y los actuadores reflejan el resultado.
- La lógica vive en `logica.py`, que es puro Python: la misma que usamos en el simulador y en las pruebas.

**Qué muestra:** el diagrama de secuencia del botón y el del Timer, y la máquina de estados.

**Preguntas probables:**
- ¿Por qué no hacer todo dentro de la interrupción? Porque una interrupción debe durar microsegundos; hacer E/S ahí puede bloquear el sistema o perder eventos.
- ¿Cómo se reparte la energía? Por niveles: se reparte por igual, quien llega a su tope se queda ahí y el sobrante va al resto; si alguien recibe menos del mínimo, se saca al conectado más tarde.

## Persona 3 — MQTT y resiliencia

**Qué dice:**
- El Pico se conecta a EMQX Cloud con TLS en el puerto 8883 y publica telemetría, eventos y estado.
- El estado se publica retenido y tiene un testamento LWT: si el Pico se cae sin avisar, el broker publica `online:false` y la web muestra un banner.
- Cuando se baja el switch de red, el Pico corta la conexión sin enviar DISCONNECT y empieza a guardar todo en `buffer.jsonl`.
- Cada línea del buffer lleva la hora original de la lectura, y el archivo se reescribe de forma atómica con `os.rename`.
- Al volver la red, se publica `red_restaurada` y el buffer se vacía en lotes de 20 mensajes con `rep:1`.

**Qué muestra:** la demo de bajar el switch, seguir cargando, subirlo y ver llegar los datos con su hora original.

**Preguntas probables:**
- ¿Qué pasa si el buffer se llena? Tiene un tope de 300 líneas y descarta las más viejas.
- ¿Cómo evitan duplicados al reenviar? El puente identifica cada mensaje por `(dispositivo, boot, seq)` y descarta los repetidos.

## Persona 4 — Base de datos

**Qué dice:**
- El puente guarda todo en SQLite: lecturas con marca de tiempo, eventos, comandos y sesiones de carga.
- La deduplicación por `(dispositivo, boot, seq)` permite reenviar sin miedo a duplicar.
- El `ts` que se guarda es el de la lectura, no el de la recepción, así que el histórico queda ordenado aunque haya habido una caída.
- Tenemos consultas listas en `sql/consultas.sql`: últimas lecturas, promedios por minuto, energía por día, sesiones de hoy, emergencias y fallas, comandos con su tiempo de respuesta, lecturas reenviadas y temperatura máxima por hora.

**Qué muestra:** ejecutar en vivo dos o tres consultas de `sql/consultas.sql` sobre `datos/voltagrid.db`.

**Preguntas probables:**
- ¿Por qué SQLite y no un servidor? Porque es embebida, no requiere instalar nada y soporta SQL estándar para los históricos.
- ¿Cómo saben cuánto tardó un comando? La tabla `comandos` guarda `ts_enviado` y `ts_ack`, y la consulta 6 calcula la diferencia.

## Persona 5 — Nube, web y demo

**Qué dice:**
- En Adafruit IO tenemos un dashboard con gauges de solar, edificio, SOC de cada bahía y temperatura, un line chart de carga total, un texto de estado y un stream de eventos.
- Los comandos salen desde Adafruit IO: momentary buttons para pausar y reanudar cada bahía, un toggle para modo solo-solar y un slider para el límite de red.
- El puente también sirve un panel web local en `127.0.0.1:8080` que se actualiza en vivo por SSE, sin librerías en el navegador.
- El plan gratis de Adafruit permite 30 datos/min, por eso la telemetría va cada 20 s y el puente tiene una cola con cupo de 25 datos/min con prioridad a eventos.
- Las potencias y la batería son simuladas a partir de los sensores de Wokwi: 1 segundo real equivale a 2 minutos de carga.

**Qué muestra:** el dashboard de Adafruit, un comando que mueve el relé y el panel web en vivo.

**Preguntas probables:**
- ¿Por qué no conectar el Pico directo a Adafruit? Porque Adafruit limita los datos por minuto y no guarda histórico; el puente agrega base de datos, validación y web.
- ¿Por qué SSE y no WebSocket? Porque el panel solo recibe datos del servidor; SSE es más simple y funciona sobre HTTP normal.

## Demo en 90 segundos

1. Abrir el panel web en http://127.0.0.1:8080 y mostrar el estado en vivo.
2. En Wokwi, presionar el botón verde: aparece el carro A con SOC inicial y empieza a cargar.
3. Presionar el botón azul: aparece el carro B y se reparte la energía entre los dos.
4. Bajar el switch de red: la web muestra el banner sin conexión y el LCD marca `*`.
5. Esperar unos segundos y subir el switch: llega `red_restaurada` y los datos reenviados con su hora original.
6. Desde Adafruit IO, pulsar `pausar_A`: el relé A se abre y la web muestra el ack.
7. Presionar el botón rojo: entra EMERGENCIA, todos los relés se abren y el buzzer suena.
8. Enviar `reset` desde Adafruit IO: la estación vuelve a NORMAL.

## Plan B si falla internet

Si no hay internet en el aula, se usa el simulador y el broker local:

```powershell
python herramientas/broker_local.py
```

```powershell
$env:EMQX_HOST="127.0.0.1"; $env:EMQX_PORT="1883"; $env:EMQX_TLS="0"; python -m backend.puente
```

```powershell
python herramientas/simulador.py --local --corte 60:90
```

El simulador usa la misma `logica.py` que el firmware, así que la demo es idéntica aunque no haya Wokwi ni EMQX.

## Cierre

VoltaGrid demuestra que un dispositivo pequeño puede repartir energía con reglas claras, sobrevivir a una caída de red sin perder datos y ser supervisado y comandado desde la nube.
