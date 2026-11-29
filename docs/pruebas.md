# Pruebas y verificación

Fecha: 29 de noviembre de 2026.

## Verificado

Suite completa: `pytest` → 91 pruebas, todas pasan; `ruff check .` sin errores.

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

## Pendiente

| Qué falta | Cómo se hará |
|---|---|
| Wokwi conectado a EMQX Cloud con TLS | Configurar `wokwi/config.py` con el deployment real y probar la conexión |
| Adafruit IO con la cuenta del proyecto | Crear los 10 feeds y el dashboard, y verificar el envío |
| Testamento LWT en EMQX real | Apagar el Pico sin DISCONNECT y verificar `online:false` |
| Capturas finales | Tomar capturas del circuito, del dashboard y del panel web |
