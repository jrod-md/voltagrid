-- VoltaGrid — consultas de históricos sobre datos/voltagrid.db (SQLite).
-- Todas usan los tiempos en epoch (segundos) y los convierten a hora local.

-- 1. ¿Cuáles son las últimas 20 lecturas recibidas?
SELECT ts, solar_kw, edificio_kw, total_kw, temp_c, estado
FROM lecturas
ORDER BY ts DESC
LIMIT 20;

-- 2. ¿Cuál fue el promedio por minuto de solar, edificio y total en la última hora?
SELECT strftime('%Y-%m-%d %H:%M', ts, 'unixepoch', 'localtime') AS minuto,
       ROUND(AVG(solar_kw), 2)    AS solar_kw,
       ROUND(AVG(edificio_kw), 2) AS edificio_kw,
       ROUND(AVG(total_kw), 2)    AS total_kw
FROM lecturas
WHERE ts >= CAST(strftime('%s', 'now') AS INTEGER) - 3600
GROUP BY minuto
ORDER BY minuto;

-- 3. ¿Cuánta energía se entregó por día y qué porcentaje fue solar?
SELECT date(ts_fin, 'unixepoch', 'localtime') AS dia,
       ROUND(SUM(kwh), 2)       AS kwh,
       ROUND(SUM(kwh_solar), 2) AS kwh_solar,
       ROUND(100.0 * SUM(kwh_solar) / NULLIF(SUM(kwh), 0), 1) AS pct_solar,
       COUNT(*)                 AS sesiones
FROM sesiones
GROUP BY dia
ORDER BY dia DESC;

-- 4. ¿Qué sesiones de carga hubo hoy en cada bahía?
SELECT bahia,
       COUNT(*)                 AS sesiones,
       ROUND(SUM(kwh), 2)       AS kwh,
       ROUND(SUM(kwh_solar), 2) AS kwh_solar
FROM sesiones
WHERE date(ts_fin, 'unixepoch', 'localtime') = date('now', 'localtime')
GROUP BY bahia
ORDER BY bahia;

-- 5. ¿Qué emergencias y fallas hubo en los últimos 7 días?
SELECT ts, tipo, bahia, datos
FROM eventos
WHERE tipo IN ('emergencia', 'emergencia_liberada', 'falla', 'falla_liberada')
  AND ts >= CAST(strftime('%s', 'now') AS INTEGER) - 7 * 86400
ORDER BY ts DESC;

-- 6. ¿Qué comandos se enviaron, con qué estado y cuánto tardó la respuesta?
SELECT cmd_id, origen, comando, ts_enviado, estado, detalle,
       ROUND(ts_ack - ts_enviado, 3) AS segundos_respuesta
FROM comandos
ORDER BY ts_enviado DESC;

-- 7. ¿Qué lecturas llegaron reenviadas desde el buffer y con cuánto retraso?
SELECT ts, ts_recibido,
       ROUND(ts_recibido - ts, 1) AS retraso_s,
       solar_kw, total_kw
FROM lecturas
WHERE reenviado = 1
ORDER BY ts_recibido DESC;

-- 8. ¿Cuál fue la temperatura máxima en cada hora?
SELECT strftime('%Y-%m-%d %H:00', ts, 'unixepoch', 'localtime') AS hora,
       ROUND(MAX(temp_c), 1) AS temp_max
FROM lecturas
GROUP BY hora
ORDER BY hora DESC;
