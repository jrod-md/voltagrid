-- VoltaGrid — esquema de la base de datos del puente (SQLite).
-- Idempotente: se puede ejecutar en cada arranque sin perder datos.
--
-- Tablas:
--   lecturas : una fila por telemetría recibida (sección 5 del contrato).
--              `ts` es el instante efectivo (ts del Pico si sync=1, si no ts_recibido).
--              UNIQUE(dispositivo, boot, seq) descarta los duplicados.
--   eventos  : una fila por evento; `datos` guarda en JSON los campos extra del tipo.
--   comandos : comandos enviados al Pico y su acuse (estado enviado | ok | error).
--   sesiones : resumen de cada sesión de carga, creado al recibir el evento
--              `desconectado` de una bahía.

CREATE TABLE IF NOT EXISTS lecturas (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  dispositivo TEXT NOT NULL,
  boot TEXT NOT NULL,
  seq INTEGER NOT NULL,
  ts REAL NOT NULL,            -- instante efectivo (epoch s): ts del Pico si sync=1, si no ts_recibido
  ts_dispositivo REAL,
  ts_recibido REAL NOT NULL,
  sync INTEGER NOT NULL,
  reenviado INTEGER NOT NULL,
  solar_kw REAL,
  edificio_kw REAL,
  limite_kw REAL,
  disponible_kw REAL,
  total_kw REAL,
  temp_c REAL,
  humedad REAL,
  estado TEXT,
  modo TEXT,
  a_conectado INTEGER,
  a_soc REAL,
  a_kw REAL,
  a_estado TEXT,
  a_kwh REAL,
  b_conectado INTEGER,
  b_soc REAL,
  b_kw REAL,
  b_estado TEXT,
  b_kwh REAL,
  UNIQUE(dispositivo, boot, seq)
);

CREATE TABLE IF NOT EXISTS eventos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  dispositivo TEXT NOT NULL,
  boot TEXT NOT NULL,
  seq INTEGER NOT NULL,
  ts REAL NOT NULL,
  ts_recibido REAL NOT NULL,
  reenviado INTEGER NOT NULL,
  tipo TEXT NOT NULL,
  bahia TEXT,
  datos TEXT,                  -- JSON con los campos extra del evento
  UNIQUE(dispositivo, boot, seq)
);

CREATE TABLE IF NOT EXISTS comandos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cmd_id TEXT NOT NULL UNIQUE,
  dispositivo TEXT NOT NULL,
  origen TEXT NOT NULL,
  comando TEXT NOT NULL,
  parametros TEXT,
  ts_enviado REAL NOT NULL,
  estado TEXT NOT NULL DEFAULT 'enviado',   -- enviado | ok | error
  detalle TEXT,
  ts_ack REAL
);

CREATE TABLE IF NOT EXISTS sesiones (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  dispositivo TEXT NOT NULL,
  boot TEXT NOT NULL,
  seq INTEGER NOT NULL,
  bahia TEXT NOT NULL,
  ts_fin REAL NOT NULL,
  soc_ini REAL,
  soc_fin REAL,
  kwh REAL,
  kwh_solar REAL,
  minutos INTEGER,
  UNIQUE(dispositivo, boot, seq)
);

CREATE INDEX IF NOT EXISTS idx_lecturas_ts ON lecturas(ts);
CREATE INDEX IF NOT EXISTS idx_eventos_ts ON eventos(ts);
CREATE INDEX IF NOT EXISTS idx_sesiones_ts_fin ON sesiones(ts_fin);
CREATE INDEX IF NOT EXISTS idx_comandos_ts_enviado ON comandos(ts_enviado);
