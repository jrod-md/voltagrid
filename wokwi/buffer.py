# Buffer local resiliente en flash (seccion 6 de docs/CONTRATO.md).
# Guarda los mensajes que no se pudieron publicar y los reenvia al volver la red.

try:
    import ujson as json
except ImportError:
    import json

import os

# En Windows os.rename falla si el destino existe; en MicroPython no hay os.replace.
_reemplazar = getattr(os, "replace", None) or os.rename


class Buffer:
    def __init__(self, ruta="buffer.jsonl", maximo=300):
        self.ruta = ruta
        self.maximo = maximo
        self._pendientes = 0
        # Cuenta las lineas ya guardadas: sobrevive a un reinicio del Pico.
        try:
            f = open(ruta, "r")
        except OSError:
            return
        try:
            for linea in f:
                if linea.strip():
                    self._pendientes += 1
        finally:
            f.close()

    def pendientes(self):
        return self._pendientes

    def guardar(self, tipo, payload):
        linea = json.dumps({"t": tipo, "p": payload}) + "\n"
        try:
            f = open(self.ruta, "a")
            try:
                f.write(linea)
            finally:
                f.close()
            self._pendientes += 1
            if self._pendientes > self.maximo:
                self._recortar()
        except OSError:
            print("buffer: no se pudo guardar el mensaje")

    def _recortar(self):
        # Deja solo las ultimas self.maximo lineas, leyendo en streaming.
        tmp = self.ruta + ".tmp"
        saltar = self._pendientes - self.maximo
        try:
            f = open(self.ruta, "r")
        except OSError:
            self._pendientes = 0
            return
        try:
            ft = open(tmp, "w")
        except OSError:
            f.close()
            return
        i = 0
        try:
            for linea in f:
                if not linea.strip():
                    continue
                if i >= saltar:
                    ft.write(linea)
                i += 1
        finally:
            f.close()
            ft.close()
        _reemplazar(tmp, self.ruta)
        self._pendientes = self.maximo

    def reenviar(self, publicar, lote=20):
        if self._pendientes <= 0:
            return 0
        tmp = self.ruta + ".tmp"
        try:
            f = open(self.ruta, "r")
        except OSError:
            self._pendientes = 0
            return 0
        try:
            ft = open(tmp, "w")
        except OSError:
            f.close()
            return 0
        enviados = 0
        quedan = 0
        detenido = False
        try:
            for linea in f:
                texto = linea.strip()
                if not texto:
                    continue
                if detenido:
                    ft.write(linea)
                    quedan += 1
                    continue
                try:
                    dato = json.loads(texto)
                    tipo = dato["t"]
                    payload = dato["p"]
                    payload["rep"] = 1
                except (ValueError, KeyError, TypeError):
                    continue  # linea corrupta: se descarta
                try:
                    ok = publicar(tipo, payload)
                except Exception:
                    ok = False
                if ok:
                    enviados += 1
                    if enviados >= lote:
                        detenido = True
                else:
                    detenido = True
                    ft.write(linea)
                    quedan += 1
        finally:
            f.close()
            ft.close()
        if quedan == 0:
            # No queda nada: se borra el archivo y el temporal.
            try:
                os.remove(tmp)
            except OSError:
                pass
            try:
                os.remove(self.ruta)
            except OSError:
                pass
            self._pendientes = 0
        else:
            _reemplazar(tmp, self.ruta)
            self._pendientes = quedan
        return enviados
