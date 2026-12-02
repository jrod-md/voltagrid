"""Pruebas de la lectura en vivo de la base (página /bd)."""

import http.client
import json
import threading
import time
from types import SimpleNamespace

import pytest

from backend.api import Difusor, crear_servidor
from backend.db import BaseDatos
from backend.explorador import MAX_SQL, ErrorConsulta, Explorador

INFINITA = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM n) SELECT COUNT(*) FROM n"
QUINIENTAS = ("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM n WHERE i<500) "
              "SELECT i FROM n")


def _evento(seq):
    return {"boot": "a1", "seq": seq, "ts": time.time(), "sync": 1, "rep": 0,
            "tipo": "conectado", "bahia": "A", "soc_ini": 20.0}


@pytest.fixture
def db(tmp_path):
    base = BaseDatos(tmp_path / "x.db")
    for seq in (1, 2, 3):
        base.guardar_evento("d1", _evento(seq), time.time())
    yield base
    base.cerrar()


@pytest.fixture
def explorador(db):
    return Explorador(db)


def test_tablas(explorador):
    datos = explorador.tablas()
    por_nombre = {t["nombre"]: t for t in datos["tablas"]}
    assert list(por_nombre) == ["comandos", "eventos", "lecturas", "sesiones"]
    assert por_nombre["eventos"]["filas"] == 3
    assert por_nombre["eventos"]["columnas"][0]["pk"] is True
    assert datos["archivo"] == "x.db" and datos["bytes"] > 0


def test_filas_nuevas_primero_y_paginadas(explorador, db):
    datos = explorador.filas("eventos", 2, 1)
    assert [f[0] for f in datos["filas"]] == [2, 1]
    assert datos["total"] == 3
    db.guardar_evento("d1", _evento(4), time.time())
    assert explorador.filas("eventos", 1)["filas"][0][0] == 4


@pytest.mark.parametrize("tabla", ["", "nada", "sqlite_master", 'eventos"; DROP TABLE eventos;--'])
def test_tabla_invalida(explorador, tabla):
    with pytest.raises(ErrorConsulta, match="no existe"):
        explorador.filas(tabla)


def test_consulta(explorador):
    datos = explorador.consulta("SELECT tipo AS t, COUNT(*) AS n FROM eventos GROUP BY tipo;")
    assert datos["columnas"] == ["t", "n"]
    assert datos["filas"] == [["conectado", 3]]
    assert datos["recortado"] is False


@pytest.mark.parametrize("sql", [
    "INSERT INTO eventos(tipo) VALUES('x')", "UPDATE eventos SET tipo='x'",
    "DELETE FROM eventos", "DROP TABLE eventos", "CREATE TABLE t(a)",
    "ATTACH DATABASE 'otra.db' AS o", "PRAGMA journal_mode=WAL", "PRAGMA query_only=OFF",
    "VACUUM", "BEGIN", "SELECT 1; DELETE FROM eventos", "SELEC 1", "SELECT * FROM nada",
    "", "   ", None, 5, "SELECT 1 --" + "x" * MAX_SQL, "SELECT zeroblob(900000000)",
    "SELECT load_extension('x')",
])
def test_consulta_rechazada_no_cambia_nada(explorador, sql):
    with pytest.raises(ErrorConsulta):
        explorador.consulta(sql)
    assert explorador.filas("eventos")["total"] == 3


def test_recorta_a_200(explorador):
    datos = explorador.consulta(QUINIENTAS)
    assert len(datos["filas"]) == 200 and datos["recortado"] is True


def test_consulta_infinita_se_cancela_y_el_puente_sigue(explorador, db):
    inicio = time.monotonic()
    with pytest.raises(ErrorConsulta, match="tardó demasiado"):
        explorador.consulta(INFINITA)
    assert time.monotonic() - inicio < 4
    assert db.guardar_evento("d1", _evento(9), time.time()) is True


def test_valores_especiales(explorador):
    assert explorador.consulta("SELECT x'0102', 9e999, NULL")["filas"] == [
        ["<binario 2 bytes>", "inf", None]]


def test_memoria():
    base = BaseDatos(":memory:")
    with pytest.raises(ErrorConsulta):
        Explorador(base).tablas()
    base.cerrar()


@pytest.fixture
def puerto(db, tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "bd.html").write_text("base", encoding="utf-8")
    app = SimpleNamespace(db=db, difusor=Difusor())
    srv = crear_servidor(app, "127.0.0.1", 0, web_dir=web)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()
    srv.server_close()


def _pedir(puerto, metodo, ruta, cuerpo=None):
    con = http.client.HTTPConnection("127.0.0.1", puerto, timeout=5)
    con.request(metodo, ruta, body=cuerpo)
    resp = con.getresponse()
    resp.read()
    con.close()
    return resp.status


@pytest.mark.parametrize("metodo,ruta,cuerpo,codigo", [
    ("GET", "/bd", None, 200), ("GET", "/api/bd", None, 200),
    ("GET", "/api/bd/filas?tabla=eventos", None, 200),
    ("GET", "/api/bd/filas?tabla=nada", None, 400), ("GET", "/api/bd/filas", None, 400),
    ("GET", "/api/bd/consulta", None, 404), ("POST", "/api/bd", "{}", 405),
    ("POST", "/api/bd/consulta", '{"sql":"SELECT 1"}', 200),
    ("POST", "/api/bd/consulta", '{"sql":"DELETE FROM eventos"}', 400),
    ("POST", "/api/bd/consulta", "{no", 400), ("POST", "/api/bd/consulta", "[]", 400),
    ("POST", "/api/bd/consulta", json.dumps({"sql": "x" * 8200}), 413),
])
def test_http(puerto, metodo, ruta, cuerpo, codigo):
    assert _pedir(puerto, metodo, ruta, cuerpo) == codigo
