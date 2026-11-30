"""Pruebas del firmware armado para Wokwi (herramientas/armar_firmware.py)."""

import struct
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "herramientas"))

import armar_firmware as af  # noqa: E402
from cargar_wokwi import config_local  # noqa: E402
from littlefs import LittleFS  # noqa: E402


def _bloques(datos):
    """Lista de (direccion, numero, total, familia, payload) de un .uf2."""
    salida = []
    for i in range(0, len(datos), 512):
        b = datos[i:i + 512]
        m0, m1, flags, direccion, largo, numero, total, familia = struct.unpack("<IIIIIIII", b[:32])
        (m2,) = struct.unpack("<I", b[508:512])
        assert (m0, m1, m2) == af.UF2_MAGIA
        salida.append((direccion, numero, total, familia, b[32:32 + largo]))
    return salida


def _montar(imagen):
    fs = LittleFS(block_size=af.BLOQUE, block_count=af.BLOQUES, read_size=32, prog_size=32,
                  lookahead_size=32, name_max=255, mount=False)
    fs.context.buffer[:] = imagen
    fs.mount()
    return fs


def test_firmware_base_no_pisa_el_sistema_de_archivos():
    """Si MicroPython creciera hasta la zona de archivos, el Pico no arrancaría."""
    base = af.BASE.read_bytes()
    fin = max(d + len(p) for d, _, _, _, p in _bloques(base))
    assert fin <= af.INICIO_FS


def test_bloques_uf2_validos():
    imagen = af.imagen_littlefs({"main.py": b"print('hola')\n"})
    bloques = _bloques(af.bloques_uf2(imagen, af.INICIO_FS))
    assert bloques
    assert [b[1] for b in bloques] == list(range(len(bloques)))
    for direccion, _, total, familia, payload in bloques:
        assert total == len(bloques)
        assert familia == af.UF2_FAMILIA_RP2040
        assert af.INICIO_FS <= direccion < af.INICIO_FS + af.BLOQUES * af.BLOQUE
        assert len(payload) == af.UF2_DATOS


def test_imagen_se_monta_con_todo_el_codigo():
    contenido = af.archivos(local=True)
    fs = _montar(af.imagen_littlefs(contenido))
    nombres = set(fs.listdir("/"))
    esperados = {p.name for p in af.CARPETA.glob("*.py")} - {"config.example.py"}
    esperados.add("config.py")
    assert nombres == esperados
    with fs.open("main.py", "rb") as f:
        assert f.read() == (af.CARPETA / "main.py").read_bytes()


def test_uf2_completo_reconstruye_la_imagen():
    """Lo que Wokwi escribe en la flash a partir del .uf2 se monta igual."""
    imagen = af.imagen_littlefs(af.archivos(local=True))
    flash = bytearray(b"\xff" * len(imagen))
    for direccion, _, _, _, payload in _bloques(af.bloques_uf2(imagen, af.INICIO_FS)):
        inicio = direccion - af.INICIO_FS
        flash[inicio:inicio + len(payload)] = payload
    fs = _montar(flash)
    assert "main.py" in fs.listdir("/")


def test_local_apunta_al_broker_de_docker_sin_clave():
    texto = af.archivos(local=True)["config.py"].decode("utf-8")
    assert 'MQTT_BROKER = "host.wokwi.internal"' in texto
    assert "MQTT_SSL = False" in texto
    assert "MQTT_PASSWORD = None" in texto


def test_config_local_reemplaza_y_agrega():
    texto = config_local('MQTT_BROKER = "x.emqx.cloud"\nMQTT_PASSWORD = "secreta"\n')
    assert "secreta" not in texto
    assert "x.emqx.cloud" not in texto
    assert "MQTT_PORT = 1883" in texto


def test_con_internet_sin_config_falla(tmp_path, monkeypatch):
    (tmp_path / "main.py").write_text("pass\n")
    (tmp_path / "config.example.py").write_text('MQTT_BROKER = ""\n')
    monkeypatch.setattr(af, "CARPETA", tmp_path)
    with pytest.raises(SystemExit):
        af.archivos(local=False)


def test_salida_configurable(tmp_path, monkeypatch):
    salida = tmp_path / "prueba.uf2"
    monkeypatch.setattr(sys, "argv", ["armar_firmware.py", "--local", "--salida", str(salida)])
    af.main()
    datos = salida.read_bytes()
    assert datos.startswith(af.BASE.read_bytes())
    assert len(datos) % 512 == 0
