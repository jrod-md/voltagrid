"""Validación de los mensajes JSON del contrato VoltaGrid (sección 5)."""

ESTADOS_EST = {"NORMAL", "LIMITADO", "FALLA", "EMERGENCIA"}
MODOS = {"normal", "solar"}
ESTADOS_BAHIA = {"LIBRE", "CARGANDO", "ESPERANDO", "PAUSADA", "COMPLETA", "DETENIDA"}
TIPOS_EVENTO = {
    "arranque", "conectado", "desconectado", "carga_completa",
    "emergencia", "emergencia_liberada", "falla", "falla_liberada",
    "red_caida", "red_restaurada", "comando",
}


def _numero(valor):
    """True si es int o float, nunca bool."""
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def _num_en_rango(d, clave, minimo, maximo, prefijo=""):
    """Comprueba que d[clave] sea un número dentro de [minimo, maximo]."""
    if clave not in d:
        return False, f"falta {prefijo}{clave}"
    valor = d[clave]
    if not _numero(valor):
        return False, f"{prefijo}{clave} no es número"
    if valor < minimo or valor > maximo:
        return False, f"{prefijo}{clave} fuera de rango"
    return True, None


def _validar_bahia(nombre, b):
    """Valida el sub-dict de una bahía (A o B)."""
    if not isinstance(b, dict):
        return False, f"{nombre} inválido"
    for clave, minimo, maximo in (("on", 0, 1), ("soc", 0, 100), ("kw", 0, 22)):
        ok, error = _num_en_rango(b, clave, minimo, maximo, prefijo=f"{nombre}.")
        if not ok:
            return False, error
    if b.get("st") not in ESTADOS_BAHIA:
        return False, f"{nombre}.st inválido"
    for clave in ("kwh", "kws"):
        if clave in b:
            ok, error = _num_en_rango(b, clave, 0, float("inf"), prefijo=f"{nombre}.")
            if not ok:
                return False, error
    return True, None


def validar_telemetria(d):
    """Valida una telemetría del contrato. Devuelve (ok, error)."""
    if not isinstance(d, dict):
        return False, "telemetria no es dict"
    if not isinstance(d.get("boot"), str) or not d["boot"]:
        return False, "boot inválido"
    if not isinstance(d.get("seq"), int) or isinstance(d.get("seq"), bool):
        return False, "seq inválido"
    if not _numero(d.get("ts")):
        return False, "ts inválido"
    for clave in ("sync", "rep"):
        ok, error = _num_en_rango(d, clave, 0, 1)
        if not ok:
            return False, error
    for clave in ("sol", "edif", "lim", "disp", "total"):
        ok, error = _num_en_rango(d, clave, 0, 100)
        if not ok:
            return False, error
    ok, error = _num_en_rango(d, "temp", -40, 125)
    if not ok:
        return False, error
    ok, error = _num_en_rango(d, "hum", 0, 100)
    if not ok:
        return False, error
    if d.get("est") not in ESTADOS_EST:
        return False, "est inválido"
    if d.get("modo") not in MODOS:
        return False, "modo inválido"
    for nombre in ("A", "B"):
        ok, error = _validar_bahia(nombre, d.get(nombre))
        if not ok:
            return False, error
    return True, None


def validar_evento(d):
    """Valida un evento del contrato. Devuelve (ok, error)."""
    if not isinstance(d, dict):
        return False, "evento no es dict"
    if not isinstance(d.get("boot"), str) or not d["boot"]:
        return False, "boot inválido"
    if not isinstance(d.get("seq"), int) or isinstance(d.get("seq"), bool):
        return False, "seq inválido"
    if not _numero(d.get("ts")):
        return False, "ts inválido"
    for clave in ("sync", "rep"):
        ok, error = _num_en_rango(d, clave, 0, 1)
        if not ok:
            return False, error
    if d.get("tipo") not in TIPOS_EVENTO:
        return False, "tipo inválido"
    if d.get("bahia") is not None and d.get("bahia") not in ("A", "B"):
        return False, "bahia inválida"
    return True, None


def validar_ack(d):
    """Valida un acuse de comando (cmd/ack). Devuelve (ok, error)."""
    if not isinstance(d, dict):
        return False, "ack no es dict"
    if not isinstance(d.get("id"), str) or not d["id"]:
        return False, "id inválido"
    if not isinstance(d.get("ok"), bool):
        return False, "ok inválido"
    if not isinstance(d.get("detalle"), str):
        return False, "detalle inválido"
    if d.get("ts") is not None and not _numero(d["ts"]):
        return False, "ts inválido"
    return True, None


def ts_efectivo(d, ts_recibido):
    """Instante efectivo: el ts del Pico si sync=1 y es creíble, si no ts_recibido."""
    ts = d.get("ts")
    if d.get("sync") == 1 and _numero(ts) and ts > 1_600_000_000:
        return ts
    return ts_recibido
