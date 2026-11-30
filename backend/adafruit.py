"""Puente hacia Adafruit IO: feeds, textos de evento y cola con cupo."""

import threading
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


class EspejoAdafruit:
    """Mantiene el toggle y el slider de Adafruit iguales a la estación.

    El toggle muestra ON solo si el último valor de `comandos` es `solar_on`, así
    que se desacomoda con un cambio hecho en el panel, con un reinicio del Pico o
    con cualquier otro botón. Aquí se compara con la telemetría y, si hace falta,
    se publica el valor real. Adafruit devuelve lo publicado por la misma
    suscripción: ese eco se reconoce y no se ejecuta como orden.
    """

    GRACIA_S = 15  # tiempo para que una orden de Adafruit llegue a la telemetría
    ECO_S = 30

    def __init__(self, reloj=time.monotonic):
        self.reloj = reloj
        self._lock = threading.Lock()
        self._mostrado = {}
        self._tocado = {}
        self._pendiente = {}
        self._ecos = []

    def entrante(self, feed, valor):
        """Anota un valor recibido. True si es una orden, False si es eco propio."""
        valor = (valor or "").strip()
        with self._lock:
            ahora = self.reloj()
            self._ecos = [eco for eco in self._ecos if ahora - eco[2] < self.ECO_S]
            for eco in self._ecos:
                if eco[0] == feed and eco[1] == valor:
                    self._ecos.remove(eco)
                    return False
            self._mostrado[feed] = valor
            self._pendiente.pop(feed, None)
            if feed == "limite-red" or valor in ("solar_on", "solar_off"):
                self._tocado[feed] = ahora
            return True

    def telemetria(self, d):
        """Compara la estación con lo que muestra Adafruit."""
        with self._lock:
            if d.get("modo") is not None:
                solar = d["modo"] == "solar"
                visto = self._mostrado.get("comandos")
                igual = visto is not None and (visto == "solar_on") == solar
                self._revisar("comandos", "solar_on" if solar else "solar_off", igual)
            if d.get("lim") is not None:
                try:
                    igual = abs(float(self._mostrado.get("limite-red")) - d["lim"]) < 0.05
                except (TypeError, ValueError):
                    igual = False
                self._revisar("limite-red", str(d["lim"]), igual)

    def _revisar(self, feed, valor, igual):
        tocado = self._tocado.get(feed)
        if igual:
            self._pendiente.pop(feed, None)
        elif tocado is None or self.reloj() - tocado >= self.GRACIA_S:
            self._pendiente[feed] = valor

    def tomar(self, maximo):
        """Valores por publicar; desde aquí se espera su eco."""
        with self._lock:
            salida = list(self._pendiente.items())[:maximo]
            for feed, valor in salida:
                del self._pendiente[feed]
                self._mostrado[feed] = valor
                self._ecos.append((feed, valor, self.reloj()))
            return salida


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
        self.espejo = EspejoAdafruit(reloj)

    def telemetria(self, d):
        """Encola la telemetría si ya pasó el intervalo mínimo desde la última."""
        self.espejo.telemetria(d)
        ahora = self.reloj()
        ultima = self._ultima_telemetria
        if ultima is not None and ahora - ultima < self.intervalo_s:
            return
        self._ultima_telemetria = ahora
        self._telemetria = [(feed, sacar(d)) for feed, sacar in FEEDS_TELEMETRIA.items()]

    def recibido(self, feed, valor):
        """True si el valor es una orden. Adafruit la cuenta en el mismo cupo."""
        es_orden = self.espejo.entrante(feed, valor)
        if es_orden:
            self._envios.append(self.reloj())
        return es_orden

    def evento(self, texto):
        """Encola un evento (se descartan los más viejos si hay más de 20)."""
        self._eventos.append(("eventos", texto))

    def tomar(self):
        """Hasta `max_por_min` datos en 60 s: controles, eventos y telemetría."""
        ahora = self.reloj()
        while self._envios and ahora - self._envios[0] >= 60:
            self._envios.popleft()
        cupo = self.max_por_min - len(self._envios)
        salida = self.espejo.tomar(max(cupo, 0))
        cupo -= len(salida)
        while cupo > 0 and self._eventos:
            salida.append(self._eventos.popleft())
            cupo -= 1
        while cupo > 0 and self._telemetria:
            salida.append(self._telemetria.pop(0))
            cupo -= 1
        for _ in salida:
            self._envios.append(ahora)
        return salida
