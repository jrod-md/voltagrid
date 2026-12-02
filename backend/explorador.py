"""Lectura en vivo de la base SQLite (página /bd). Nunca escribe."""

import math
import sqlite3
import time
from pathlib import Path

MAX_FILAS = 200
MAX_SQL = 4000
MAX_CELDA = 1_000_000
SEGUNDOS_MAX = 1.0

PERMITIDAS = {
    sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE,
}


class ErrorConsulta(Exception):
    """Error que se le muestra a la persona."""


def _celda(valor):
    """Valor que se puede enviar como JSON."""
    if isinstance(valor, bytes):
        return f"<binario {len(valor)} bytes>"
    if isinstance(valor, float) and not math.isfinite(valor):
        return str(valor)
    return valor


def _filas(filas):
    return [[_celda(v) for v in fila] for fila in filas]


class Explorador:
    """Consulta el archivo con una conexión aparte, abierta en solo lectura."""

    def __init__(self, db):
        self._db = db

    def _leer(self, funcion):
        """Ejecuta `funcion(con)`. Toma el lock del puente: nadie escribe a la vez."""
        if self._db.ruta == ":memory:":
            raise ErrorConsulta("La base está en memoria: no se puede explorar")
        uri = Path(self._db.ruta).resolve().as_uri() + "?mode=ro"
        con = None
        with self._db._lock:
            limite = time.monotonic() + SEGUNDOS_MAX
            try:
                con = sqlite3.connect(uri, uri=True, timeout=2)
                con.execute("PRAGMA query_only=ON")
                con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_CELDA)
                con.set_progress_handler(lambda: int(time.monotonic() > limite), 1000)
                return funcion(con)
            except sqlite3.Error as error:
                if str(error) == "interrupted":
                    raise ErrorConsulta(
                        "La consulta tardó demasiado y se canceló") from error
                raise ErrorConsulta(str(error)) from error
            finally:
                if con is not None:
                    con.close()

    @staticmethod
    def _nombres(con):
        return [f[0] for f in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND substr(name, 1, 7) <> 'sqlite_' ORDER BY name")]

    def tablas(self):
        """Tablas con su número de filas, columnas y sentencia de creación."""
        def leer(con):
            salida = []
            for nombre in self._nombres(con):
                total = con.execute(f'SELECT COUNT(*) FROM "{nombre}"').fetchone()[0]
                crear = con.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
                    (nombre,)).fetchone()[0]
                columnas = [
                    {"nombre": c[1], "tipo": c[2], "obligatoria": bool(c[3]), "pk": bool(c[5])}
                    for c in con.execute(f'PRAGMA table_info("{nombre}")')]
                salida.append({"nombre": nombre, "filas": total,
                               "columnas": columnas, "sql": crear})
            return salida

        tablas = self._leer(leer)
        ruta = Path(self._db.ruta)
        return {"archivo": ruta.name, "bytes": ruta.stat().st_size, "tablas": tablas}

    def filas(self, tabla, limite=50, desplazar=0):
        """Filas de una tabla, las más nuevas primero."""
        def leer(con):
            if tabla not in self._nombres(con):
                raise ErrorConsulta("La tabla no existe")
            total = con.execute(f'SELECT COUNT(*) FROM "{tabla}"').fetchone()[0]
            cur = con.execute(
                f'SELECT * FROM "{tabla}" ORDER BY rowid DESC LIMIT ? OFFSET ?',
                (limite, desplazar))
            return {"tabla": tabla, "columnas": [c[0] for c in cur.description],
                    "filas": _filas(cur.fetchall()), "total": total}

        return self._leer(leer)

    def consulta(self, sql):
        """Ejecuta un único SELECT escrito por la persona."""
        if not isinstance(sql, str) or not sql.strip():
            raise ErrorConsulta("Escribe una consulta")
        if len(sql) > MAX_SQL:
            raise ErrorConsulta("La consulta es demasiado larga")
        negada = []

        def autorizar(accion, *_):
            if accion in PERMITIDAS:
                return sqlite3.SQLITE_OK
            negada.append(accion)
            return sqlite3.SQLITE_DENY

        def leer(con):
            con.set_authorizer(autorizar)
            inicio = time.monotonic()
            try:
                cur = con.execute(sql)
                if cur.description is None:
                    raise ErrorConsulta("Solo se permiten consultas SELECT")
                columnas = [c[0] for c in cur.description]
                filas = cur.fetchmany(MAX_FILAS + 1)
            except sqlite3.Error as error:
                if negada:
                    raise ErrorConsulta("Solo se permiten consultas SELECT") from error
                if "one statement" in str(error):
                    raise ErrorConsulta("Escribe una sola consulta") from error
                raise
            return {"columnas": columnas, "filas": _filas(filas[:MAX_FILAS]),
                    "recortado": len(filas) > MAX_FILAS,
                    "ms": round((time.monotonic() - inicio) * 1000, 1)}

        return self._leer(leer)
