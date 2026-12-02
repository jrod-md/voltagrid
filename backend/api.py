"""Servidor HTTP del puente VoltaGrid: API JSON, SSE y archivos estáticos."""

import json
import logging
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .explorador import ErrorConsulta, Explorador

RAIZ = Path(__file__).resolve().parents[1]

TIPOS = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".ttf": "font/ttf",
    ".json": "application/json; charset=utf-8",
}

RUTAS_GET = {
    "/api/estado", "/api/historial", "/api/eventos", "/api/sesiones",
    "/api/comandos", "/api/resumen", "/api/stream",
    "/api/bd", "/api/bd/filas",
}

COMANDOS_VALIDOS = {"pausar", "reanudar", "limite", "modo", "reset", "ping"}


def validar_comando_web(d):
    """Valida un comando recibido por la web. Devuelve (ok, error)."""
    if not isinstance(d, dict):
        return False, "comando no es dict"
    if set(d) - {"cmd", "bahia", "valor"}:
        return False, "claves no permitidas"
    cmd = d.get("cmd")
    if cmd not in COMANDOS_VALIDOS:
        return False, "cmd inválido"
    if cmd in ("pausar", "reanudar"):
        if d.get("bahia") not in ("A", "B"):
            return False, "bahia inválida"
    elif cmd == "limite":
        valor = d.get("valor")
        if not isinstance(valor, (int, float)) or isinstance(valor, bool):
            return False, "valor inválido"
        if valor < 3 or valor > 22:
            return False, "valor fuera de rango"
    elif cmd == "modo":
        if d.get("valor") not in ("normal", "solar"):
            return False, "valor inválido"
    return True, None


class Difusor:
    """Reparte mensajes a las colas de los clientes SSE."""

    def __init__(self):
        self._lock = threading.Lock()
        self._colas = []

    def suscribir(self):
        """Crea y registra una cola nueva."""
        cola = queue.Queue(maxsize=100)
        with self._lock:
            self._colas.append(cola)
        return cola

    def desuscribir(self, cola):
        """Quita una cola de la lista de suscriptores."""
        with self._lock:
            if cola in self._colas:
                self._colas.remove(cola)

    def publicar(self, tipo, datos):
        """Envía (tipo, datos) a todas las colas; descarta si están llenas."""
        with self._lock:
            colas = list(self._colas)
        for cola in colas:
            try:
                cola.put_nowait((tipo, datos))
            except queue.Full:
                pass

    def cantidad(self):
        """Número de suscriptores activos."""
        with self._lock:
            return len(self._colas)


def crear_servidor(app, host, puerto, web_dir=None):
    """Crea el servidor HTTP con las rutas del puente."""
    raiz_web = Path(web_dir) if web_dir else RAIZ / "web"
    explorador = Explorador(app.db)

    class Handler(BaseHTTPRequestHandler):
        server_version = "VoltaGrid/1.0"

        def log_message(self, formato, *args):
            logging.debug(formato, *args)

        # --- utilidades -------------------------------------------------

        def _json(self, codigo, datos):
            cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def _entero(self, params, clave, defecto, minimo, maximo):
            try:
                valor = int(params.get(clave, [defecto])[0])
            except (TypeError, ValueError):
                return defecto
            if valor < minimo or valor > maximo:
                return defecto
            return valor

        # --- GET --------------------------------------------------------

        def do_GET(self):
            ruta = urlparse(self.path)
            camino = ruta.path
            params = parse_qs(ruta.query)
            if camino == "/api/estado":
                self._json(200, {
                    "online": app.ultimo["online"],
                    "telemetria": app.ultimo["telemetria"],
                    "actualizado": app.ultimo["actualizado"],
                })
            elif camino == "/api/historial":
                minutos = self._entero(params, "minutos", 60, 1, 1440)
                self._json(200, {"puntos": app.db.historial(minutos)})
            elif camino == "/api/eventos":
                limite = self._entero(params, "limite", 50, 1, 200)
                self._json(200, {"eventos": app.db.eventos(limite)})
            elif camino == "/api/sesiones":
                limite = self._entero(params, "limite", 20, 1, 100)
                self._json(200, {"sesiones": app.db.sesiones(limite)})
            elif camino == "/api/comandos":
                limite = self._entero(params, "limite", 20, 1, 100)
                self._json(200, {"comandos": app.db.comandos(limite)})
            elif camino == "/api/resumen":
                self._resumen()
            elif camino == "/api/stream":
                self._stream()
            elif camino == "/api/bd":
                self._explorar(explorador.tablas)
            elif camino == "/api/bd/filas":
                self._explorar(
                    explorador.filas, params.get("tabla", [""])[0],
                    self._entero(params, "limite", 50, 1, 200),
                    self._entero(params, "desplazar", 0, 0, 10_000_000))
            elif camino == "/bd":
                self._estatico("/bd.html")
            elif camino.startswith("/api/"):
                self._json(404, {"error": "no existe"})
            else:
                self._estatico(camino)

        def _explorar(self, funcion, *args):
            try:
                datos = funcion(*args)
            except ErrorConsulta as error:
                self._json(400, {"error": str(error)})
                return
            self._json(200, datos)

        def _resumen(self):
            energia = app.db.energia_hoy()
            kwh = energia["kwh"]
            kwh_solar = energia["kwh_solar"]
            telemetria = app.ultimo["telemetria"]
            if telemetria:
                a = telemetria.get("A") or {}
                b = telemetria.get("B") or {}
                kwh += (a.get("kwh", 0) or 0) + (b.get("kwh", 0) or 0)
                kwh_solar += (a.get("kws", 0) or 0) + (b.get("kws", 0) or 0)
            pct = (kwh_solar / kwh * 100) if kwh else 0
            self._json(200, {
                "kwh": round(kwh, 2),
                "kwh_solar": round(kwh_solar, 2),
                "pct_solar": round(pct, 1),
                "co2_kg": round(kwh_solar * app.config.factor_co2, 2),
                "ahorro": round(kwh_solar * app.config.tarifa, 2),
                "sesiones": energia["sesiones"],
            })

        def _stream(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            cola = app.difusor.suscribir()
            try:
                self.wfile.write(b"event: hola\ndata: {}\n\n")
                self.wfile.flush()
                while True:
                    try:
                        tipo, datos = cola.get(timeout=15)
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                        continue
                    texto = json.dumps(datos, ensure_ascii=False)
                    self.wfile.write(f"event: {tipo}\ndata: {texto}\n\n".encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            finally:
                app.difusor.desuscribir(cola)

        def _estatico(self, camino):
            relativo = unquote(camino).lstrip("/") or "index.html"
            destino = (raiz_web / relativo).resolve()
            try:
                destino.relative_to(raiz_web.resolve())
            except ValueError:
                self._json(404, {"error": "no existe"})
                return
            if not destino.is_file():
                self._json(404, {"error": "no existe"})
                return
            tipo = TIPOS.get(destino.suffix.lower(), "application/octet-stream")
            datos = destino.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", tipo)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(datos)))
            self.end_headers()
            self.wfile.write(datos)

        # --- POST -------------------------------------------------------

        def do_POST(self):
            camino = urlparse(self.path).path
            if camino == "/api/comando":
                self._comando()
            elif camino == "/api/bd/consulta":
                ok, datos = self._leer_json(8192)
                if ok and isinstance(datos, dict):
                    self._explorar(explorador.consulta, datos.get("sql"))
                elif ok:
                    self._json(400, {"error": "JSON inválido"})
            elif camino in RUTAS_GET:
                self._json(405, {"error": "método no soportado"})
            elif camino.startswith("/api/"):
                self._json(404, {"error": "no existe"})
            else:
                self._json(405, {"error": "método no soportado"})

        def _leer_json(self, maximo):
            """Cuerpo JSON como (True, datos); si falla, responde y da (False, None)."""
            try:
                largo = int(self.headers.get("Content-Length", 0))
            except (TypeError, ValueError):
                largo = 0
            if largo > maximo:
                self._json(413, {"error": "cuerpo demasiado grande"})
                return False, None
            cuerpo = self.rfile.read(largo) if largo > 0 else b""
            try:
                return True, json.loads(cuerpo.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._json(400, {"error": "JSON inválido"})
                return False, None

        def _comando(self):
            leido, datos = self._leer_json(2048)
            if not leido:
                return
            ok, error = validar_comando_web(datos)
            if not ok:
                self._json(400, {"error": error})
                return
            cmd_id = app.enviar_comando(datos, "web")
            self._json(202, {"id": cmd_id})

        # --- otros métodos ----------------------------------------------

        def _no_soportado(self):
            self._json(405, {"error": "método no soportado"})

        do_PUT = _no_soportado
        do_DELETE = _no_soportado
        do_PATCH = _no_soportado
        do_OPTIONS = _no_soportado

    servidor = ThreadingHTTPServer((host, puerto), Handler)
    servidor.daemon_threads = True
    return servidor
