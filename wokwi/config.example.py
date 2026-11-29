# Plantilla de configuracion de VoltaGrid: copiar a config.py y rellenar.
# config.py esta ignorado por git porque lleva las credenciales reales.

# --- WiFi ---
WIFI_SSID = "Wokwi-GUEST"
WIFI_PASS = ""
WIFI_TIMEOUT_S = 15

# --- Broker MQTT (EMQX Cloud, TLS 8883) ---
MQTT_BROKER = "tu-deployment.emqxsl.com"
MQTT_PORT = 8883
MQTT_USER = "usuario_pico"
MQTT_PASSWORD = "cambia_esto"
MQTT_SSL = True
MQTT_KEEPALIVE = 60

# --- Identidad del dispositivo (seccion 5 del contrato) ---
DISPOSITIVO = "est-01"
PREFIJO = "voltagrid/est-01/"

# --- Ritmos del bucle principal ---
TICK_MS = 1000
TELEMETRIA_S = 5
BUFFER_TELEMETRIA_S = 10
BUFFER_MAX = 300
LOTE_REENVIO = 20
REINTENTO_RED_S = 10

# --- Sensores ---
LDR_INVERTIDO = True    # Verificado en Wokwi: el módulo LDR baja el voltaje con más luz
PIN_LDR = 26
PIN_POT = 27
PIN_DHT = 15

# --- Entradas con interrupcion ---
PIN_BTN_A = 10
PIN_BTN_B = 11
PIN_PARO = 12
PIN_RED = 9

# --- Actuadores ---
PIN_RELE_A = 16
PIN_RELE_B = 17
PIN_R = 18
PIN_G = 19
PIN_B = 20
PIN_BUZZER = 21

# --- LCD por I2C ---
PIN_SDA = 4
PIN_SCL = 5
LCD_ADDR = 0x27
