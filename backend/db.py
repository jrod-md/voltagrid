"""Capa de datos del puente VoltaGrid: SQLite con acceso serializado por lock."""

import json
import math
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

from .validacion import ts_efectivo

RUTA_ESQUEMA = Path(__file__).resolve().parents[1] / "sql" / "esquema.sql"


class BaseDatos:
    """Base SQLite del puente; un lock protege todas las operaciones."""

    def __init__(self, ruta):
        self.ruta = str(ruta)
        if self.ruta != ":memory:":
            Path(self.ruta).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._con = sqlite3.connect(self.ruta, check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        if self.ruta != ":memory:":
            # Sin WAL: en Docker Desktop la base vive en una carpeta compartida
            # con Windows (./datos), donde WAL no es confiable y se perdieron
            # escrituras al reiniciar el contenedor. Cada commit va al archivo.
            self._con.execute("PRAGMA journal_mode=DELETE")
        with self._lock:
            self._con.executescript(RUTA_ESQUEMA.read_text(encoding="utf-8"))
            self._con.commit()

    def cerrar(self):
        """Cierra la conexión."""
        with self._lock:
            self._con.close()

    # --- Escritura ---------------------------------------------------------

    def guardar_lectura(self, dispositivo, d, ts_recibido):
        """Guarda una telemetría. Devuelve True si insertó, False si era duplicada."""
        a = d.get("A") or {}
        b = d.get("B") or {}
        ts = ts_efectivo(d, ts_recibido)
        sql = """INSERT OR IGNORE INTO lecturas
            (dispositivo, boot, seq, ts, ts_dispositivo, ts_recibido, sync, reenviado,
             solar_kw, edificio_kw, limite_kw, disponible_kw, total_kw, temp_c, humedad,
             estado, modo,
             a_conectado, a_soc, a_kw, a_estado, a_kwh,
             b_conectado, b_soc, b_kw, b_estado, b_kwh)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"""
        valores = (
            dispositivo, d.get("boot"), d.get("seq"), ts, d.get("ts"), ts_recibido,
            int(d.get("sync", 0)), int(d.get("rep", 0)),
            d.get("sol"), d.get("edif"), d.get("lim"), d.get("disp"), d.get("total"),
            d.get("temp"), d.get("hum"), d.get("est"), d.get("modo"),
            int(a.get("on", 0)), a.get("soc"), a.get("kw"), a.get("st"), a.get("kwh", 0),
            int(b.get("on", 0)), b.get("soc"), b.get("kw"), b.get("st"), b.get("kwh", 0),
        )
        with self._lock:
            cur = self._con.execute(sql, valores)
            self._con.commit()
            return cur.rowcount == 1

    def guardar_evento(self, dispositivo, d, ts_recibido):
        """Guarda un evento (y la sesión si es `desconectado`). True si insertó."""
        ts = ts_efectivo(d, ts_recibido)
        extra = {k: v for k, v in d.items()
                 if k not in ("boot", "seq", "ts", "sync", "rep", "tipo", "bahia")}
        with self._lock:
            cur = self._con.execute(
                """INSERT OR IGNORE INTO eventos
                   (dispositivo, boot, seq, ts, ts_recibido, reenviado, tipo, bahia, datos)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (dispositivo, d.get("boot"), d.get("seq"), ts, ts_recibido,
                 int(d.get("rep", 0)), d.get("tipo"), d.get("bahia"),
                 json.dumps(extra, ensure_ascii=False)))
            insertado = cur.rowcount == 1
            if insertado and d.get("tipo") == "desconectado":
                self._con.execute(
                    """INSERT OR IGNORE INTO sesiones
                       (dispositivo, boot, seq, bahia, ts_fin, soc_ini, soc_fin,
                        kwh, kwh_solar, minutos)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (dispositivo, d.get("boot"), d.get("seq"), d.get("bahia"), ts,
                     d.get("soc_ini"), d.get("soc_fin"), d.get("kwh"),
                     d.get("kwh_solar"), d.get("min")))
            self._con.commit()
            return insertado

    def registrar_comando(self, cmd_id, dispositivo, origen, comando, parametros, ts_enviado):
        """Registra un comando enviado al Pico con estado inicial 'enviado'."""
        with self._lock:
            self._con.execute(
                """INSERT OR IGNORE INTO comandos
                   (cmd_id, dispositivo, origen, comando, parametros, ts_enviado)
                   VALUES (?,?,?,?,?,?)""",
                (cmd_id, dispositivo, origen, comando,
                 json.dumps(parametros or {}, ensure_ascii=False), ts_enviado))
            self._con.commit()

    def actualizar_ack(self, cmd_id, ok, detalle, ts_ack):
        """Marca el comando como 'ok' o 'error'. False si el cmd_id no existía."""
        with self._lock:
            cur = self._con.execute(
                "UPDATE comandos SET estado=?, detalle=?, ts_ack=? WHERE cmd_id=?",
                ("ok" if ok else "error", detalle, ts_ack, cmd_id))
            self._con.commit()
            return cur.rowcount > 0

    # --- Consultas ---------------------------------------------------------

    def historial(self, minutos=60, max_puntos=300, ahora=None):
        """Lecturas de los últimos `minutos`, submuestreadas a `max_puntos`."""
        ahora = time.time() if ahora is None else ahora
        desde = ahora - minutos * 60
        with self._lock:
            filas = self._con.execute(
                """SELECT ts, solar_kw, edificio_kw, total_kw, disponible_kw, limite_kw,
                          temp_c, a_kw, b_kw, a_soc, b_soc, estado, reenviado
                   FROM lecturas WHERE ts >= ? ORDER BY ts""", (desde,)).fetchall()
        datos = [dict(f) for f in filas]
        if len(datos) > max_puntos:
            paso = math.ceil(len(datos) / max_puntos)
            ultima = datos[-1]
            datos = datos[::paso]
            if datos[-1] is not ultima:
                datos.append(ultima)
        return datos

    def eventos(self, limite=50):
        """Eventos más recientes primero, con `datos` ya parseado a dict."""
        with self._lock:
            filas = self._con.execute(
                """SELECT id, ts, tipo, bahia, reenviado, datos FROM eventos
                   ORDER BY ts DESC, id DESC LIMIT ?""", (limite,)).fetchall()
        salida = []
        for fila in filas:
            evento = dict(fila)
            try:
                evento["datos"] = json.loads(evento["datos"]) if evento["datos"] else {}
            except (TypeError, ValueError):
                evento["datos"] = {}
            salida.append(evento)
        return salida

    def sesiones(self, limite=20):
        """Sesiones de carga más recientes primero."""
        with self._lock:
            filas = self._con.execute(
                """SELECT id, bahia, ts_fin, soc_ini, soc_fin, kwh, kwh_solar, minutos
                   FROM sesiones ORDER BY ts_fin DESC, id DESC LIMIT ?""", (limite,)).fetchall()
        return [dict(f) for f in filas]

    def comandos(self, limite=20):
        """Comandos más recientes primero, con `parametros` ya parseado a dict."""
        with self._lock:
            filas = self._con.execute(
                """SELECT cmd_id, origen, comando, parametros, ts_enviado, estado, detalle, ts_ack
                   FROM comandos ORDER BY ts_enviado DESC, id DESC LIMIT ?""", (limite,)).fetchall()
        salida = []
        for fila in filas:
            comando = dict(fila)
            try:
                texto = comando["parametros"]
                comando["parametros"] = json.loads(texto) if texto else {}
            except (TypeError, ValueError):
                comando["parametros"] = {}
            salida.append(comando)
        return salida

    def energia_hoy(self, ahora=None):
        """Energía total y solar de las sesiones terminadas hoy (día local)."""
        ahora = time.time() if ahora is None else ahora
        inicio = datetime.fromtimestamp(ahora).replace(hour=0, minute=0, second=0, microsecond=0)
        desde = inicio.timestamp()
        hasta = desde + 86400
        with self._lock:
            fila = self._con.execute(
                """SELECT COALESCE(SUM(kwh), 0) AS kwh,
                          COALESCE(SUM(kwh_solar), 0) AS kwh_solar,
                          COUNT(*) AS sesiones
                   FROM sesiones WHERE ts_fin >= ? AND ts_fin < ?""", (desde, hasta)).fetchone()
        return {"kwh": float(fila["kwh"]),
                "kwh_solar": float(fila["kwh_solar"]),
                "sesiones": int(fila["sesiones"])}

    def ultima_lectura(self):
        """Última lectura guardada (todas las columnas) o None."""
        with self._lock:
            fila = self._con.execute(
                "SELECT * FROM lecturas ORDER BY ts DESC, id DESC LIMIT 1").fetchone()
        return dict(fila) if fila else None

    def contar(self):
        """Número de filas de cada tabla."""
        with self._lock:
            return {tabla: self._con.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]
                    for tabla in ("lecturas", "eventos", "comandos", "sesiones")}
