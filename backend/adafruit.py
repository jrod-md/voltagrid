"""Puente hacia Adafruit IO: feeds, textos de evento y cola con cupo."""

import time
from collections import deque

# feed -> función que extrae el valor de la telemetría
FEEDS_TELEMETRIA = {
    "solar-kw": lambda d: d.get("sol"),
    "edificio-kw": lambda d: d.get("edif"),
    "carga-total-kw": lambda d: d.get("total"),
    "bahia-a-soc": lambda d: (d.get("A") or {}).get("soc"),
    "bahia-b-soc": lambda d: (d.get("B") or {}).get("soc"),
    "temperatura": lambda d: d.get("temp"),
    "estado": lambda d: d.get("est"),
}


def texto_evento(ev):
    """Texto corto en español para un evento (máximo 80 caracteres)."""
    tipo = ev.get("tipo")
    bahia = ev.get("bahia") or "?"
    if tipo == "arranque":
        texto = "Estación encendida"
    elif tipo == "conectado":
        texto = "Carro conectado en bahía {} ({:.0f}%)".format(bahia, ev.get("soc_ini") or 0)
    elif tipo == "desconectado":
        texto = "Bahía {} liberada: {:.1f} kWh ({:.1f} solar)".format(
            bahia, ev.get("kwh") or 0, ev.get("kwh_solar") or 0)
    elif tipo == "carga_completa":
        texto = "Bahía {}: carga completa".format(bahia)
    elif tipo == "emergencia":
        texto = "PARO DE EMERGENCIA"
    elif tipo == "emergencia_liberada":
        texto = "Emergencia liberada"
    elif tipo == "falla":
        texto = "Falla por temperatura ({:.0f} °C)".format(ev.get("temp") or 0)
    elif tipo == "falla_liberada":
        texto = "Temperatura normal de nuevo"
    elif tipo == "red_caida":
        texto = "Estación sin internet"
    elif tipo == "red_restaurada":
        texto = "Internet restaurado ({} pendientes)".format(ev.get("pendientes") or 0)
    elif tipo == "comando":
        cmd = ev.get("cmd") or "?"
        texto = "Comando {}: {}".format(cmd, "aplicado" if ev.get("ok") else "rechazado")
    else:
        texto = str(tipo) if tipo else "?"
    if ev.get("rep") == 1:
        texto += " (reenviado)"
    return texto


def traducir_comando(feed, valor):
    """Traduce un feed de Adafruit IO a un comando del contrato, o None."""
    if feed == "comandos":
        texto = (valor or "").strip()
        if texto in ("pausar_A", "reanudar_A", "pausar_B", "reanudar_B"):
            accion, bahia = texto.split("_")
            return {"cmd": accion, "bahia": bahia}
        if texto == "solar_on":
            return {"cmd": "modo", "valor": "solar"}
        if texto == "solar_off":
            return {"cmd": "modo", "valor": "normal"}
        if texto == "reset":
            return {"cmd": "reset"}
        return None
    if feed == "limite-red":
        try:
            numero = float(valor)
        except (TypeError, ValueError):
            return None
        if 3 <= numero <= 22:
            return {"cmd": "limite", "valor": round(numero, 1)}
        return None
    return None


class ColaAdafruit:
    """Cola con prioridad a eventos que respeta el plan gratis (30 datos/min)."""

    def __init__(self, intervalo_s=20, max_por_min=25, reloj=time.monotonic):
        self.intervalo_s = intervalo_s
        self.max_por_min = max_por_min
        self.reloj = reloj
        self._eventos = deque(maxlen=20)
        self._telemetria = []
        self._ultima_telemetria = None
        self._envios = deque()

    def telemetria(self, d):
        """Encola la telemetría si ya pasó el intervalo mínimo desde la última."""
        ahora = self.reloj()
        ultima = self._ultima_telemetria
        if ultima is not None and ahora - ultima < self.intervalo_s:
            return
        self._ultima_telemetria = ahora
        self._telemetria = [(feed, sacar(d)) for feed, sacar in FEEDS_TELEMETRIA.items()]

    def evento(self, texto):
        """Encola un evento (se descartan los más viejos si hay más de 20)."""
        self._eventos.append(("eventos", texto))

    def tomar(self):
        """Devuelve hasta `max_por_min` datos en 60 s, eventos primero."""
        ahora = self.reloj()
        while self._envios and ahora - self._envios[0] >= 60:
            self._envios.popleft()
        cupo = self.max_por_min - len(self._envios)
        salida = []
        while cupo > 0 and self._eventos:
            salida.append(self._eventos.popleft())
            cupo -= 1
        while cupo > 0 and self._telemetria:
            salida.append(self._telemetria.pop(0))
            cupo -= 1
        for _ in salida:
            self._envios.append(ahora)
        return salida
