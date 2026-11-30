# Pruebas y verificación

Fecha: 29 de noviembre de 2026.

## Verificado

Suite completa: `pytest` → 127 pruebas, todas pasan; `ruff check .` sin errores.

| Qué se probó | Cómo | Resultado |
|---|---|---|
| Lógica de reparto, aceptación del carro, simulación de batería y máquina de estados | pytest `tests/test_logica.py` | Todas pasan |
| Buffer local: guardar, tope de 300 líneas, escritura atómica y reenvío en lotes | pytest `tests/test_buffer.py` | Todas pasan |
| Validación de mensajes entrantes y lista blanca de comandos | pytest `tests/test_validacion.py` | Todas pasan |
| Base de datos: inserción, deduplicación por `(dispositivo, boot, seq)` y consultas | pytest `tests/test_db.py` | Todas pasan |
| Cliente de Adafruit IO: cola con cupo 25/min y prioridad a eventos | pytest `tests/test_adafruit.py` | Todas pasan |
| API JSON y servidor web | pytest `tests/test_api.py` | Todas pasan |
| Puente: suscripción, validación, guardado y reenvío | pytest `tests/test_puente.py` | Todas pasan |
| Escritura de archivo y `os.rename` atómico en MicroPython | Wokwi Pico W MicroPython 1.28 | Funciona |
| Timer periódico e interrupciones de hardware | Wokwi Pico W MicroPython 1.28 | Funcionan |
| Arranque completo del firmware sin red | Wokwi: firmware completo arranca | LCD muestra `Sol1.5 Edif0.0` / `NORMAL *` |
| Botón A conecta un carro | Wokwi: presionar botón A | LCD muestra `A 25% 7.4kW` |
| Prueba integral local: simulador + broker local + puente | `herramientas/simulador.py --local --corte 60:90` | Telemetría guardada en SQLite |
| Caída de red de 20 s y reenvío | Simulador con corte de 20 s | 3 mensajes del buffer llegaron con `reenviado=1` y su hora original (retraso 20 s) |
| Comando "Pausar A" desde la web | Pulsar el botón en el panel web | Ack "Bahía A pausada" en menos de 1 s |
| Panel web en dos tamaños | Navegador a 1440 px y 375 px | Se ve correctamente en ambos |

## Prueba real de punta a punta

Wokwi for VS Code (Pico W, MicroPython 1.29) conectado al EMQX Cloud real por TLS 8883, con el puente guardando en SQLite y enviando a Adafruit IO.

| Qué se probó | Cómo | Resultado |
|---|---|---|
| Pico de Wokwi conectado a EMQX Cloud | Arrancar el firmware y escuchar `voltagrid/#` | `online:true`, evento `arranque` y telemetría cada 5 s |
| Puente hacia SQLite y Adafruit IO | Revisar la base y el `last_value` de cada feed | 26 lecturas en 3 min; los feeds de telemetría y eventos actualizados (`limite-red` seguía vacío) |
| Comando desde la web | `POST /api/comando` con `limite 15` | Ack "Límite de red 15.0 kW" en 1 s, con `ts_ack` en SQLite |
| Comando desde Adafruit IO | Valor `pausar_A` en el feed `comandos` | Ack "Bahía A pausada" en 2 s, origen `adafruit` |
| Paro de emergencia | Botón rojo | Evento `emergencia` y estado `EMERGENCIA` |
| Testamento LWT | Switch a la izquierda (cierra el socket sin DISCONNECT) | El broker publicó `online:false` 2 s después |
| Caída de red y reenvío con hora original | Switch a la izquierda y luego a la derecha | `red_caida` con hora 12:05:38 llegó a las 12:05:56 con `rep:1`; 23 lecturas reenviadas y ninguna duplicada |
| Hora sin NTP | Firmware relanzado sin reiniciar la simulación (NTP da `ETIMEDOUT`) | Mensajes con `sync:0` y el puente usa la hora de llegada; el Pico reintenta NTP cada 60 s |

## Arranque con Docker

Probado el 29 de noviembre de 2026 con Docker Desktop 4.74 en Windows 11, usando `iniciar.cmd`.

| Modo | Qué se probó | Resultado |
|---|---|---|
| `-Offline -Simulador` | Broker local, puente y estación virtual en contenedores | Lecturas guardándose en `datos/voltagrid.db`; comando `pausar B` desde la web con ack `ok` |
| `-Offline` con Wokwi | Pico W de Wokwi (VS Code) cargado con `cargar_wokwi.py --local`, conectado al broker de Docker por `host.wokwi.internal` | Telemetría llegando al panel; comando `limite 15` aplicado por el Pico con ack `ok` |
| Con internet | Puente en contenedor contra EMQX Cloud (TLS) y Adafruit IO | Telemetría del Pico por EMQX; comando `limite 11` con ack en 5.6 s; feed `estado` de Adafruit actualizado |
| `-Detener` | Apagado completo | Contenedores y red eliminados; la base queda en `datos/` |

Durante la prueba apareció un error: con el Pico sin NTP, el ack quedaba con una hora anterior al envío del comando. Ahora el puente guarda el ack con su hora de llegada, porque el ack nunca pasa por el buffer.

Segunda ronda, desde un clon nuevo de `main` sin imagen ni caché de build:

- Sin `.env`, el modo con internet se detiene con el mensaje que indica usar `-Offline`.
- `-Offline -Simulador` arranca en 24 s sin errores.
- Pico real de Wokwi con `-Offline` (`ping` → `pong` en 1.4 s) y con internet (`ping` → `pong` en 4.4 s, feed `estado` de Adafruit actualizado).

En esta ronda apareció un problema: Wokwi para VS Code no libera el puerto 4000 cuando se corta una conexión, y `cargar_wokwi.py` se quedaba conectado mostrando la consola. Ahora el script sube los archivos, arranca `main.py` y se desconecta; la consola queda en la Wokwi Terminal de VS Code.

Tercera ronda, firmware automático. Subir el código con mpremote después de cada arranque no servía para la exposición: al detener o reiniciar la simulación Wokwi recarga el `.uf2` y se borran los archivos. Ahora `herramientas/armar_firmware.py` arma `wokwi/voltagrid.uf2` con el sistema de archivos littlefs del Pico ya cargado (mismo formato que se leyó del Pico: 212 bloques de 4 KB al final de la flash), e `iniciar.ps1` lo corre dentro de Docker.

- `-Offline`: Start Simulator y el Pico arranca `main.py` solo; telemetría en el panel sin subir nada.
- El firmware armado en Docker es idéntico byte a byte al armado en la máquina.
- Con internet: Start Simulator y el Pico llega por EMQX (TLS) al panel; los feeds de Adafruit IO se actualizan.
- Caída de red con el switch: corte a las 19:36:22; al volver llegaron las 3 lecturas guardadas y el evento `red_caida` con `reenviado = 1` (4 pendientes, 4 recibidos).

En esta ronda aparecieron dos errores:

- En Wokwi `os.urandom` repite la misma secuencia en cada simulación, así que el Pico usaba el mismo `boot` en cada arranque y el puente descartaba como duplicados sus mensajes hasta pasar el `seq` del arranque anterior. Ahora el `boot` mezcla la hora (NTP) con el azar.
- El switch solo cerraba MQTT y el WiFi seguía encendido. Ahora apaga el WiFi y lo vuelve a encender al reconectar.
- Al cambiar de modo se perdieron los eventos de la prueba del switch: SQLite en modo WAL no es confiable sobre la carpeta compartida de Docker Desktop (`./datos`). Ahora la base usa `journal_mode=DELETE`; se comprobó que las lecturas siguen ahí después de reiniciar el contenedor y que Windows las ve en el archivo.

Cuarta ronda, laptop reiniciada, `iniciar.cmd` y Wokwi con internet:

- Docker y el puente arrancaron solos; el Pico llegó al panel y 8 de 8 feeds de Adafruit IO coincidieron con la base (`verificar_adafruit.py`).
- Comando `solar_off` publicado en el feed `comandos`: ack `ok` en 2.0 s.
- Con dos carros cargando: LIMITADO con 12.2 kW disponibles; a 47.7 °C cada bahía bajó a 3.7 kW; a 62.2 °C ambas a 0 kW (FALLA); al enfriar volvieron a cargar.
- Paro de emergencia: ambas bahías a 0 kW. Se libera desde el panel.
- Switch de red: 5 mensajes guardados, 5 recibidos con `reenviado = 1`.
- Simulador detenido: el testamento MQTT dejó la estación fuera de línea (tarda más de 78 s, porque el keepalive es de 60 s; el panel avisa antes, a los 12 s sin datos).

Sin internet no había forma de liberar la emergencia. Ahora se libera con el botón rojo: se suelta y se sostiene 5 s en una segunda pulsación (la que activó el paro nunca lo libera). Probado con pruebas unitarias. En Wokwi el historial registra una liberación sin ninguna orden remota, 19 s después del paro.

El dashboard de Adafruit IO nunca había funcionado: sus 15 bloques se crearon sin feed, porque la API espera la key del feed (`solar-kw`) y se le mandó el id numérico, que acepta sin error. Las pruebas anteriores publicaban directo en los feeds y por eso no lo vieron. `herramientas/dashboard_adafruit.py` ahora lo arma (feeds, estilo y posición) y `verificar_adafruit.py` falla si un bloque no está enlazado. Comprobado por la API: 15 de 15 enlazados. Probado a mano desde el navegador: Pausar y Reanudar A y B, Solo solar, límite 5 y 11 kW y Liberar; los 9 comandos llegaron con origen `adafruit`, el Pico los aplicó y el ack tardó entre 1.8 y 5.6 s (reparto comprobado en la base: 6.6 + 6.6 kW, y 7.4 kW para el otro carro al pausar uno).

Quinta ronda, laptop conectada al hotspot de un teléfono (datos móviles), Wokwi en VS Code:

- Al cambiar de red con VS Code abierto, el Pico de Wokwi no conectó, aunque la laptop y el puente sí. Conectó después de cerrar VS Code y abrirlo de nuevo.
- 12 comandos (7 desde Adafruit, 5 desde el panel), todos aplicados; ack entre 1.8 y 4.5 s.
- Corte de 70 s con el switch: 9 mensajes guardados, 9 recibidos con `reenviado = 1`.
- 8 de 8 feeds coincidieron con la base y 15 de 15 bloques estaban enlazados.
- Fallas encontradas: un cambio hecho en el panel no se veía en el toggle ni en el slider de Adafruit; cualquier otro botón de Adafruit apagaba el toggle (comparten feed); un solo corte generó tres eventos `red_caida`.

Las tres quedaron corregidas. La sincronización se probó contra Adafruit IO real con la estación simulada en Python: panel a Adafruit en unos 5 s, sin comandos creados por el eco y sin revertir órdenes a los 35 s. La primera pasada superó el límite de 30 datos/min de Adafruit (el puente no contaba las órdenes del dashboard); corregido, la segunda pasó sin avisos. Repetido con Wokwi por el hotspot: el toggle y el slider siguieron al panel, al presionar otro botón en modo solar el toggle volvió a ON en 1 s, un corte de 61 s generó un solo `red_caida` con 6 de 6 mensajes recuperados, y el panel mostró "Estación sin conexión" y "sin datos nuevos" durante el corte (el tiempo exacto no se midió).

Sexta ronda, panel rediseñado con Wokwi en VS Code:

- Los dos carros de 15.5 % y 26.6 % hasta carga completa, con la pintura del carro siguiendo el porcentaje.
- 7 comandos (6 desde el panel, 1 desde Adafruit), todos aplicados; ack entre 1.8 y 3.9 s. Incluye límite, modo solar y normal, pausar y reanudar.
- Falla por temperatura a 69 °C y liberación al enfriar.
- Paro de emergencia con el botón, liberado desde el panel.
- Corte de 20 s con el switch: el panel mostró la estación sin conexión y al volver se reenviaron los 2 mensajes guardados.
- Clon limpio de la rama en la misma laptop: ruff, pytest y la prueba de punta a punta pasan.

No probado: otra laptop, ni el arranque en macOS o Linux (el `docker compose` es el mismo, pero no se corrió en esos sistemas).

## Pendiente

| Qué falta | Cómo se hará |
|---|---|
| Capturas del dashboard de Adafruit y del panel web | El panel ya está rediseñado; faltan las capturas |
