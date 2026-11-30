"""Pruebas del dashboard de Adafruit IO (herramientas/dashboard_adafruit.py)."""

import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "herramientas"))

import dashboard_adafruit as da  # noqa: E402

from backend.adafruit import traducir_comando  # noqa: E402

COLUMNAS = {"xl": 16, "lg": 16, "md": 12, "sm": 8, "xs": 1}


def _bloques_correctos():
    return [{"name": nombre, "visual_type": tipo, "properties": copy.deepcopy(propiedades),
             "block_feeds": [{"feed": {"key": feed}}]}
            for nombre, tipo, feed, propiedades in da.BLOQUES.values()]


def test_nombres_sin_repetir():
    nombres = [b[0] for b in da.BLOQUES.values()]
    assert len(set(nombres)) == len(nombres)


@pytest.mark.parametrize("tamano", sorted(da.DISENOS))
def test_diseno_completo_y_sin_encimarse(tamano):
    posiciones = da.DISENOS[tamano]
    assert set(posiciones) == set(da.BLOQUES)
    ocupadas = set()
    for x, y, w, h in posiciones.values():
        assert x + w <= COLUMNAS[tamano]
        celdas = {(i, j) for i in range(x, x + w) for j in range(y, y + h)}
        assert not celdas & ocupadas
        ocupadas |= celdas


def test_botones_y_toggle_mandan_comandos_que_el_puente_entiende():
    for nombre, tipo, feed, propiedades in da.BLOQUES.values():
        if tipo == "momentary_button":
            valores = [propiedades["value"]]
        elif tipo == "toggle_button":
            valores = [propiedades["onValue"], propiedades["offValue"]]
        elif tipo == "slider":
            valores = [propiedades["min"], propiedades["max"]]
        else:
            continue
        for valor in valores:
            assert traducir_comando(feed, valor) is not None, (nombre, valor)


def test_dashboard_correcto_no_tiene_problemas():
    assert da.problemas(_bloques_correctos()) == []


def test_detecta_bloque_sin_feed_con_feed_equivocado_y_faltante():
    """Los 15 bloques estuvieron sin feed y nadie lo notó hasta abrir Adafruit."""
    bloques = _bloques_correctos()
    bloques[0]["block_feeds"] = []
    bloques[1]["block_feeds"] = [{"feed": {"key": "solar-kw"}}]
    faltante = bloques.pop()
    lista = "\n".join(da.problemas(bloques))
    assert "{}: enlazado a ningún feed".format(bloques[0]["name"]) in lista
    assert "{}: enlazado a ['solar-kw']".format(bloques[1]["name"]) in lista
    assert "{}: hay 0 bloques".format(faltante["name"]) in lista


def test_detecta_propiedad_cambiada():
    bloques = _bloques_correctos()
    bloques[-1]["properties"]["max"] = "100"
    assert da.problemas(bloques) == ["Límite de red: max no es '22'"]
