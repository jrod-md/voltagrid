"""Arma el dashboard VoltaGrid de Adafruit IO: bloques, feeds, estilo y posición.

Uso (con VoltaGrid corriendo con internet):
    docker compose exec puente python herramientas/dashboard_adafruit.py

Se puede correr las veces que haga falta: actualiza los bloques que ya existen
(los busca por nombre), crea los que falten y no borra ninguno.

Usa AIO_USUARIO y AIO_CLAVE del entorno del puente; nunca los imprime.
"""

import json
import os
import sys
import urllib.error
import urllib.request

API = "https://io.adafruit.com/api/v2/"
DASHBOARD = "voltagrid"

NEGRO = "#111111"
NARANJA = "#FF6B1A"


def gauge(maximo, unidad, decimales=1, alerta=""):
    return {"minValue": "0", "maxValue": str(maximo), "label": unidad, "ringWidth": "10",
            "decimalPlaces": str(decimales), "minWarning": "", "maxWarning": str(alerta)}


def boton(texto, valor, color=NEGRO):
    return {"text": texto, "value": valor, "release": "",
            "backgroundColorLight": color, "backgroundColor": color}


# id corto: (nombre, tipo, feed, propiedades). Los nombres no se repiten.
BLOQUES = {
    "solar": ("Solar", "gauge", "solar-kw", gauge(6, "kW")),
    "edificio": ("Edificio", "gauge", "edificio-kw", gauge(8, "kW")),
    "bat_a": ("Batería A", "gauge", "bahia-a-soc", gauge(100, "%", 0)),
    "bat_b": ("Batería B", "gauge", "bahia-b-soc", gauge(100, "%", 0)),
    "carga": ("Potencia entregada a los carros (kW)", "line_chart",
              "carga-total-kw",
              {"historyHours": "1", "xAxisLabel": "Hora", "yAxisLabel": "kW",
               "yAxisMin": "0", "yAxisMax": "16", "yAxisScale": "linear",
               "decimalPlaces": "1", "rawDataOnly": True, "steppedLine": False,
               "gridLines": True, "feedColor0": NARANJA}),
    "temp": ("Temperatura", "gauge", "temperatura",
             gauge(80, "°C", 1, alerta=45)),
    "estado": ("Estado de la estación", "text", "estado", {"fontSize": "48"}),
    # El color del stream es un tema, pero la API solo acepta hex: #63de00 es el verde
    # oscuro en modo claro y cualquier otro hex sale verde fosforescente.
    "eventos": ("Eventos", "stream", "eventos",
                {"historyHours": "24", "fontSize": "16", "fontColor": "#63de00",
                 "showTimestamp": "yes", "showName": "no", "showGroupName": "no",
                 "showLocation": "no", "errors": "no"}),
    "pausar_a": ("Pausar A", "momentary_button", "comandos",
                 boton("Pausar A", "pausar_A")),
    "reanudar_a": ("Reanudar A", "momentary_button", "comandos",
                   boton("Reanudar A", "reanudar_A")),
    "pausar_b": ("Pausar B", "momentary_button", "comandos",
                 boton("Pausar B", "pausar_B")),
    "reanudar_b": ("Reanudar B", "momentary_button", "comandos",
                   boton("Reanudar B", "reanudar_B")),
    "reset": ("Emergencia", "momentary_button", "comandos",
              boton("Liberar", "reset", NARANJA)),
    "modo": ("Solo solar", "toggle_button", "comandos",
             {"onText": "ON", "onValue": "solar_on", "offText": "OFF", "offValue": "solar_off"}),
    "limite": ("Límite de red", "slider", "limite-red",
               {"min": "3", "max": "22", "step": "0.5", "label": "kW", "decimalPlaces": "1"}),
}

# Posiciones (x, y, ancho, alto). Adafruit usa 16 columnas en lg y xl, 12 en md,
# 8 en sm y 1 en xs.
ANCHO = {
    "solar": (0, 0, 4, 3), "edificio": (4, 0, 4, 3),
    "bat_a": (8, 0, 4, 3), "bat_b": (12, 0, 4, 3),
    "carga": (0, 3, 8, 4), "temp": (8, 3, 4, 4), "estado": (12, 3, 4, 2),
    "modo": (12, 5, 2, 2), "reset": (14, 5, 2, 2),
    "eventos": (0, 7, 8, 4), "limite": (8, 7, 8, 2),
    "pausar_a": (8, 9, 2, 2), "reanudar_a": (10, 9, 2, 2),
    "pausar_b": (12, 9, 2, 2), "reanudar_b": (14, 9, 2, 2),
}
# El toggle crece con el ancho del bloque y tapa su título: en cada tamaño el
# bloque se queda más angosto que el doble de su alto.
GRANDE = dict(ANCHO, modo=(12, 5, 1, 2), reset=(13, 5, 3, 2))
MEDIANO = {
    "solar": (0, 0, 3, 3), "edificio": (3, 0, 3, 3),
    "bat_a": (6, 0, 3, 3), "bat_b": (9, 0, 3, 3),
    "carga": (0, 3, 6, 4), "temp": (6, 3, 3, 4), "estado": (9, 3, 3, 2), "reset": (9, 5, 3, 2),
    "eventos": (0, 7, 6, 6), "limite": (6, 7, 6, 2),
    "pausar_a": (6, 9, 2, 2), "reanudar_a": (8, 9, 2, 2), "modo": (10, 9, 2, 4),
    "pausar_b": (6, 11, 2, 2), "reanudar_b": (8, 11, 2, 2),
}
ANGOSTO = {
    "solar": (0, 0, 4, 3), "edificio": (4, 0, 4, 3),
    "bat_a": (0, 3, 4, 3), "bat_b": (4, 3, 4, 3),
    "temp": (0, 6, 4, 3), "estado": (4, 6, 4, 3), "carga": (0, 9, 8, 4),
    "pausar_a": (0, 13, 2, 2), "reanudar_a": (2, 13, 2, 2),
    "pausar_b": (4, 13, 2, 2), "reanudar_b": (6, 13, 2, 2),
    "modo": (0, 15, 2, 2), "reset": (2, 15, 6, 2),
    "limite": (0, 17, 8, 2), "eventos": (0, 19, 8, 4),
}
ORDEN_CELULAR = ("estado", "solar", "edificio", "bat_a", "bat_b", "temp", "carga", "pausar_a",
                 "reanudar_a", "pausar_b", "reanudar_b", "modo", "reset", "limite", "eventos")


def celular():
    """Una sola columna, en el orden en que se usa."""
    posiciones, y = {}, 0
    for corto in ORDEN_CELULAR:
        alto = 3 if corto == "modo" else ANGOSTO[corto][3]
        posiciones[corto] = (0, y, 1, alto)
        y += alto
    return posiciones


DISENOS = {"xl": GRANDE, "lg": ANCHO, "md": MEDIANO, "sm": ANGOSTO, "xs": celular()}


class Cliente:
    def __init__(self, usuario, clave):
        self.base = API + usuario
        self.clave = clave

    def pedir(self, metodo, ruta, cuerpo=None):
        datos = None if cuerpo is None else json.dumps(cuerpo).encode("utf-8")
        pedido = urllib.request.Request(
            self.base + ruta, data=datos, method=metodo,
            headers={"X-AIO-Key": self.clave, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(pedido, timeout=20) as respuesta:
                return json.loads(respuesta.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as error:
            detalle = error.read().decode("utf-8", "replace")[:200]
            raise SystemExit("Adafruit respondió {} en {} {}: {}".format(
                error.code, metodo, ruta, detalle)) from error


def feeds_de(bloque):
    """Keys de los feeds enlazados a un bloque."""
    return [(f.get("feed") or {}).get("key") for f in bloque.get("block_feeds") or []]


def problemas(bloques):
    """Diferencias entre los bloques de Adafruit y BLOQUES (lista de textos)."""
    por_nombre = {}
    for bloque in bloques:
        por_nombre.setdefault(bloque["name"], []).append(bloque)
    lista = []
    for nombre, tipo, feed, propiedades in BLOQUES.values():
        encontrados = por_nombre.get(nombre, [])
        if len(encontrados) != 1:
            lista.append("{}: hay {} bloques con ese nombre".format(nombre, len(encontrados)))
            continue
        bloque = encontrados[0]
        if bloque["visual_type"] != tipo:
            lista.append("{}: es {} y debía ser {}".format(nombre, bloque["visual_type"], tipo))
        if feeds_de(bloque) != [feed]:
            lista.append("{}: enlazado a {} y debía ser {}".format(
                nombre, feeds_de(bloque) or "ningún feed", feed))
        for clave, valor in propiedades.items():
            if (bloque.get("properties") or {}).get(clave) != valor:
                lista.append("{}: {} no es {!r}".format(nombre, clave, valor))
    return lista


def main():
    usuario = os.environ.get("AIO_USUARIO", "")
    clave = os.environ.get("AIO_CLAVE", "")
    if not usuario or not clave:
        sys.exit("Faltan AIO_USUARIO / AIO_CLAVE (corre esto dentro del puente con internet).")
    cliente = Cliente(usuario, clave)
    ruta = "/dashboards/" + DASHBOARD
    if DASHBOARD not in [d["key"] for d in cliente.pedir("GET", "/dashboards")]:
        cliente.pedir("POST", "/dashboards", {"name": "VoltaGrid", "key": DASHBOARD})

    existentes = {b["name"]: b for b in cliente.pedir("GET", ruta + "/blocks")}
    ids = {}
    for corto, (nombre, tipo, feed, propiedades) in BLOQUES.items():
        bloque = existentes.get(nombre)
        x, y, w, h = ANCHO[corto]
        cuerpo = {"name": nombre, "visual_type": tipo, "properties": propiedades,
                  "column": x, "row": y, "size_x": w, "size_y": h}
        # Adafruit quiere la key del feed: con el id numérico crea el bloque sin enlazar.
        if bloque is None or feeds_de(bloque) != [feed]:
            cuerpo["block_feeds"] = [{"feed_id": feed, "group_id": "default"}]
        if bloque is None:
            bloque = cliente.pedir("POST", ruta + "/blocks", cuerpo)
        else:
            cliente.pedir("PUT", "{}/blocks/{}".format(ruta, bloque["id"]), cuerpo)
        ids[corto] = str(bloque["id"])
        print("  {:38} -> {}".format(nombre, feed))

    disenos = {}
    for tamano, posiciones in DISENOS.items():
        disenos[tamano] = [{"x": x, "y": y, "w": w, "h": h, "i": ids[corto]}
                           for corto, (x, y, w, h) in posiciones.items()]
    cliente.pedir("PUT", ruta, {"color_mode": "light", "block_borders": True})
    # El PUT del dashboard ignora `layouts`; esta es la ruta que usa su editor.
    cliente.pedir("POST", ruta + "/update_layouts", {"layouts": disenos})

    final = cliente.pedir("GET", ruta)
    lista = problemas(cliente.pedir("GET", ruta + "/blocks"))
    for tamano, esperado in disenos.items():
        actual = {p["i"]: (p["x"], p["y"], p["w"], p["h"])
                  for p in final.get("layouts", {}).get(tamano, [])}
        for p in esperado:
            if actual.get(p["i"]) != (p["x"], p["y"], p["w"], p["h"]):
                lista.append("posición {} del bloque {}: {}".format(
                    tamano, p["i"], actual.get(p["i"])))
    if final.get("color_mode") != "light":
        lista.append("el modo de color no quedó claro")
    for texto in lista:
        print("  XX  " + texto)
    print("Dashboard listo." if not lista else "{} cosas no quedaron.".format(len(lista)))
    sys.exit(1 if lista else 0)


if __name__ == "__main__":
    main()
