# Configuración de la nube

Este documento explica cómo dejar listos EMQX Cloud y Adafruit IO para VoltaGrid, y cómo comprobar que cada paso quedó bien.

## A) EMQX Cloud Serverless

1. Crear una cuenta en EMQX Cloud y desplegar un deployment **Serverless** (plan gratis).
2. Anotar el host del deployment y el puerto **8883** (TLS).
3. En **Authentication**, crear dos usuarios:
   - uno para el Pico (por ejemplo `usuario_pico`),
   - otro para el puente (por ejemplo `usuario_puente`).
4. Poner las credenciales del Pico en `wokwi/config.py`:

   ```python
   MQTT_BROKER = "tu-deployment.emqxsl.com"
   MQTT_PORT = 8883
   MQTT_USER = "usuario_pico"
   MQTT_PASSWORD = "..."
   MQTT_SSL = True
   ```

5. Poner las credenciales del puente en `.env`:

   ```
   EMQX_HOST=tu-deployment.emqxsl.com
   EMQX_PORT=8883
   EMQX_USUARIO=usuario_puente
   EMQX_CLAVE=...
   EMQX_TLS=1
   ```

**Nota sobre TLS**: el Pico usa TLS sin verificar el certificado del servidor, porque MicroPython en Wokwi no trae el almacén de certificados del sistema. El puente sí verifica el certificado con los certificados del sistema operativo.

## B) Adafruit IO

1. Crear una cuenta nueva para el proyecto.
2. Crear los 10 feeds con las keys exactas del contrato (sección 8):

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

3. Obtener la **AIO Key** (botón de la llave amarilla) y ponerla en `.env`:

   ```
   AIO_USUARIO=tu_usuario
   AIO_CLAVE=tu_aio_key
   ```

4. Crear un dashboard llamado **VoltaGrid** con estos bloques:
   - Gauge `solar-kw` (rango 0–6).
   - Gauge `edificio-kw` (rango 0–8).
   - Line chart `carga-total-kw`.
   - Gauge `bahia-a-soc` y `bahia-b-soc` (rango 0–100).
   - Gauge `temperatura` (rango 0–80, alerta a 45 y 60).
   - Text `estado`.
   - Stream `eventos`.
   - Momentary buttons que envían al feed `comandos` los valores `pausar_A`, `reanudar_A`, `pausar_B`, `reanudar_B`, `reset`.
   - Toggle con on `solar_on` y off `solar_off` al feed `comandos`.
   - Slider 3–22 paso 0.5 al feed `limite-red`.

### Límites del plan gratis

El plan gratis de Adafruit IO permite **10 feeds** y **30 datos/min**. El puente respeta ese límite con una cola con cupo de 25 datos/min y prioridad a los eventos: la telemetría se envía cada 20 s (7 datos) y los eventos salen al ocurrir, pero si el cupo se llena, la telemetría espera.

## C) Comprobación rápida

- **EMQX**: en la consola del deployment, ver el cliente del Pico conectado y los tópicos `voltagrid/est-01/...` con tráfico.
- **Puente**: en la terminal del puente, ver los mensajes validados y guardados.
- **SQLite**: abrir `datos/voltagrid.db` y confirmar que crecen las filas de `lecturas` y `eventos`.
- **Adafruit IO**: ver los gauges moverse y el stream de eventos con texto.
- **Comandos**: pulsar un momentary button y ver el ack en la web y en la tabla `comandos`.
- **Web**: abrir http://127.0.0.1:8080 y ver el panel en vivo.
