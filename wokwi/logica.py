"""Lógica pura de la estación de carga VoltaGrid.

Corre igual en CPython 3.11+ y en MicroPython 1.28 (Raspberry Pi Pico W):
sin imports salvo `random` (dentro de la función por defecto) y sin
características que MicroPython no soporte.
"""

SOLAR_MAX_KW = 6.0
EDIFICIO_MAX_KW = 8.0
LIMITE_RED_KW = 11.0
CARGADOR_MAX_KW = 7.4
CARGA_MIN_KW = 1.4
BATERIA_KWH = 60.0
ACELERACION = 120
TEMP_REDUCIR_C = 45.0
TEMP_FALLA_C = 60.0
TEMP_REARME_C = 50.0
LIMITE_MIN_KW = 3.0
LIMITE_MAX_KW = 22.0


def _aleatorio_defecto():
    """Número aleatorio 0..1 con el generador del Pico W."""
    import random
    return random.getrandbits(16) / 65535


def _es_numero(valor):
    """True si es int o float (los bool no cuentan)."""
    if isinstance(valor, bool):
        return False
    return isinstance(valor, int) or isinstance(valor, float)


def _recortar(texto):
    """Deja el texto en exactamente 16 caracteres."""
    return "{:<16}".format(texto)[:16]


def disponible_kw(solar, edificio, limite, modo):
    """Energía disponible para los carros (kW). Nunca negativa."""
    if modo == "solar":
        valor = solar
    else:
        valor = max(0.0, limite - edificio) + solar
    if valor < 0.0:
        return 0.0
    return valor


def acepta_kw(soc):
    """Potencia que el carro acepta según su SOC (kW)."""
    if soc >= 100:
        return 0.0
    if soc < 80:
        return CARGADOR_MAX_KW
    valor = CARGADOR_MAX_KW * (100 - soc) / 20
    if valor < CARGA_MIN_KW:
        return CARGA_MIN_KW
    return valor


def tope_bahia(soc, temp):
    """Tope de la bahía: cargador (con calor al 50 %) y aceptación del carro."""
    if temp >= TEMP_REDUCIR_C:
        tope_cargador = CARGADOR_MAX_KW * 0.5
    else:
        tope_cargador = CARGADOR_MAX_KW
    acepta = acepta_kw(soc)
    if acepta < tope_cargador:
        return acepta
    return tope_cargador


def _niveles(disponible, activos):
    """Llenado por niveles: reparte `disponible` respetando los topes."""
    asignado = {}
    for nombre, orden, tope in activos:
        asignado[nombre] = 0.0
    pendientes = list(activos)
    restante = disponible
    while pendientes and restante > 1e-9:
        cuota = restante / len(pendientes)
        sobrante = 0.0
        siguen = []
        for nombre, orden, tope in pendientes:
            falta = tope - asignado[nombre]
            if falta <= cuota + 1e-9:
                asignado[nombre] = tope
                sobrante += cuota - falta
            else:
                asignado[nombre] += cuota
                siguen.append((nombre, orden, tope))
        restante = sobrante
        pendientes = siguen
    return asignado


def repartir(disponible, candidatos):
    """Reparte la energía entre los candidatos elegibles (nombre, orden, tope)."""
    valores = {}
    for nombre, orden, tope in candidatos:
        valores[nombre] = 0.0
    activos = []
    for nombre, orden, tope in candidatos:
        activos.append((nombre, orden, tope))
    asignado = {}
    while activos:
        asignado = _niveles(disponible, activos)
        bajo = None
        for nombre, orden, tope in activos:
            if asignado[nombre] < CARGA_MIN_KW - 1e-9:
                if bajo is None or orden > bajo[1]:
                    bajo = (nombre, orden)
        if bajo is None:
            break
        restantes = []
        for item in activos:
            if item[0] != bajo[0]:
                restantes.append(item)
        activos = restantes
    for nombre, orden, tope in activos:
        valores[nombre] = asignado[nombre]
    for nombre in valores:
        valores[nombre] = round(valores[nombre], 1)
    while True:
        suma = 0.0
        for nombre in valores:
            suma += valores[nombre]
        if suma <= disponible + 1e-9:
            break
        mayor = None
        for nombre in valores:
            if valores[nombre] > 0.0:
                if mayor is None or valores[nombre] > valores[mayor]:
                    mayor = nombre
        if mayor is None:
            break
        valores[mayor] = round(valores[mayor] - 0.1, 1)
    return valores


class Bahia:
    """Una bahía de carga (un carro)."""

    def __init__(self, nombre):
        self.nombre = nombre
        self.conectado = False
        self.soc = 0.0
        self.pausada = False
        self.orden = 0
        self.kw = 0.0
        self.estado = "LIBRE"
        self.soc_ini = 0.0
        self.kwh = 0.0
        self.kwh_solar = 0.0
        self.seg_sim = 0.0
        self.completa_avisada = False

    def conectar(self, soc_inicial, orden):
        """Inicia una sesión de carga nueva."""
        self.conectado = True
        self.soc = soc_inicial
        self.soc_ini = soc_inicial
        self.orden = orden
        self.pausada = False
        self.kwh = 0.0
        self.kwh_solar = 0.0
        self.seg_sim = 0.0
        self.completa_avisada = False
        self.kw = 0.0

    def desconectar(self):
        """Cierra la sesión, deja la bahía LIBRE y devuelve el resumen."""
        resumen = {
            "soc_ini": round(self.soc_ini, 1),
            "soc_fin": round(self.soc, 1),
            "kwh": round(self.kwh, 2),
            "kwh_solar": round(self.kwh_solar, 2),
            "min": int(self.seg_sim / 60 + 0.5),
        }
        self.conectado = False
        self.kw = 0.0
        self.pausada = False
        self.soc = 0.0
        self.kwh = 0.0
        self.kwh_solar = 0.0
        self.estado = "LIBRE"
        return resumen

    def a_dict(self):
        """Vista compacta para la telemetría."""
        if self.conectado:
            on = 1
        else:
            on = 0
        # kwh/kws: energía de la sesión en curso (total y solar), para la web y el resumen.
        return {
            "on": on,
            "soc": round(self.soc, 1),
            "kw": self.kw,
            "st": self.estado,
            "kwh": round(self.kwh, 2),
            "kws": round(self.kwh_solar, 2),
        }


def _linea_bahia(bahia):
    """Línea de LCD de una bahía."""
    if not bahia.conectado:
        return bahia.nombre + " libre"
    if bahia.estado == "COMPLETA":
        return bahia.nombre + " lleno"
    if bahia.estado == "PAUSADA":
        return bahia.nombre + " {}% pausa".format(int(bahia.soc))
    if bahia.estado == "DETENIDA":
        return bahia.nombre + " {}% detenida".format(int(bahia.soc))
    if bahia.estado == "CARGANDO":
        return bahia.nombre + " {}% {:.1f}kW".format(int(bahia.soc), bahia.kw)
    return bahia.nombre + " {}% espera".format(int(bahia.soc))


class Estacion:
    """Estado completo de la estación de carga."""

    def __init__(self, aleatorio=None):
        if aleatorio is None:
            aleatorio = _aleatorio_defecto
        self.aleatorio = aleatorio
        self.limite = LIMITE_RED_KW
        self.modo = "normal"
        self.emergencia = False
        self.paro_armado = False
        self.falla = False
        self.estado = "NORMAL"
        self.bahias = {"A": Bahia("A"), "B": Bahia("B")}
        self.solar = 0.0
        self.edificio = 0.0
        self.temp = 25.0
        self.hum = 50.0
        self.disp = 0.0
        self.total = 0.0
        self._orden = 0

    def alternar_bahia(self, nombre):
        """Conecta o desconecta el carro de una bahía."""
        if nombre not in self.bahias:
            return []
        bahia = self.bahias[nombre]
        if not bahia.conectado:
            self._orden += 1
            soc_ini = round(15 + self.aleatorio() * 25, 1)
            bahia.conectar(soc_ini, self._orden)
            return [{"tipo": "conectado", "bahia": nombre, "soc_ini": soc_ini}]
        resumen = bahia.desconectar()
        evento = {"tipo": "desconectado", "bahia": nombre}
        for clave in resumen:
            evento[clave] = resumen[clave]
        return [evento]

    def activar_emergencia(self):
        """Paro de emergencia: corta toda la carga."""
        if self.emergencia:
            return []
        self.emergencia = True
        for nombre in self.bahias:
            self.bahias[nombre].kw = 0.0
        return [{"tipo": "emergencia"}]

    def liberar_emergencia(self):
        """Quita la emergencia (comando reset o botón rojo sostenido)."""
        self.paro_armado = False
        if not self.emergencia:
            return []
        self.emergencia = False
        return [{"tipo": "emergencia_liberada"}]

    def pulsar_paro(self):
        """Pulsación del botón rojo: para, o arma la liberación si ya estaba parada.

        La pulsación que activa el paro nunca lo libera, aunque se quede hundida:
        hay que soltar el botón y volver a pulsarlo.
        """
        self.paro_armado = self.emergencia
        return self.activar_emergencia()

    def sostener_paro(self):
        """El botón rojo cumplió el tiempo sostenido: libera si estaba armado."""
        if not self.paro_armado:
            return []
        return self.liberar_emergencia()

    def aplicar_comando(self, cmd):
        """Aplica un comando MQTT. Devuelve (ok, detalle, eventos)."""
        ok = False
        detalle = "Comando desconocido"
        eventos = []
        nombre = "?"
        if isinstance(cmd, dict) and "cmd" in cmd:
            nombre = cmd["cmd"]
            if nombre == "pausar" or nombre == "reanudar":
                bahia = cmd.get("bahia")
                if bahia in self.bahias:
                    if nombre == "pausar":
                        self.bahias[bahia].pausada = True
                        detalle = "Bahía " + bahia + " pausada"
                    else:
                        self.bahias[bahia].pausada = False
                        detalle = "Bahía " + bahia + " reanudada"
                    ok = True
                else:
                    ok = False
                    detalle = "Bahía inválida"
            elif nombre == "limite":
                valor = cmd.get("valor")
                if _es_numero(valor) and LIMITE_MIN_KW <= float(valor) <= LIMITE_MAX_KW:
                    self.limite = float(valor)
                    ok = True
                    detalle = "Límite de red {:.1f} kW".format(self.limite)
                else:
                    ok = False
                    detalle = "Límite fuera de rango (3-22 kW)"
            elif nombre == "modo":
                valor = cmd.get("valor")
                if valor == "normal" or valor == "solar":
                    self.modo = valor
                    ok = True
                    if valor == "solar":
                        detalle = "Modo solar"
                    else:
                        detalle = "Modo normal"
                else:
                    ok = False
                    detalle = "Modo inválido"
            elif nombre == "reset":
                ok = True
                eventos.extend(self.liberar_emergencia())
                if eventos:
                    detalle = "Emergencia liberada"
                else:
                    detalle = "Sin emergencia activa"
            elif nombre == "ping":
                ok = True
                detalle = "pong"
        eventos.append({"tipo": "comando", "cmd": nombre, "ok": ok})
        return (ok, detalle, eventos)

    def paso(self, solar, edificio, temp, hum, dt_s):
        """Un tick de control: sensores -> reparto -> batería -> estados."""
        eventos = []
        self.solar = solar
        self.edificio = edificio
        if temp is not None:
            self.temp = temp
        if hum is not None:
            self.hum = hum
        if not self.falla and self.temp >= TEMP_FALLA_C:
            self.falla = True
            eventos.append({"tipo": "falla", "temp": round(self.temp, 1)})
        elif self.falla and self.temp < TEMP_REARME_C:
            self.falla = False
            eventos.append({"tipo": "falla_liberada", "temp": round(self.temp, 1)})
        self.disp = round(disponible_kw(self.solar, self.edificio, self.limite, self.modo), 1)
        if self.emergencia or self.falla:
            for nombre in self.bahias:
                bahia = self.bahias[nombre]
                bahia.kw = 0.0
                if bahia.conectado:
                    bahia.estado = "DETENIDA"
                else:
                    bahia.estado = "LIBRE"
            self.total = 0.0
            if self.emergencia:
                self.estado = "EMERGENCIA"
            else:
                self.estado = "FALLA"
            return eventos
        candidatos = []
        for nombre in self.bahias:
            bahia = self.bahias[nombre]
            if bahia.conectado and not bahia.pausada and bahia.soc < 100:
                tope = tope_bahia(bahia.soc, self.temp)
                if tope > 0:
                    candidatos.append((nombre, bahia.orden, tope))
        kw = repartir(self.disp, candidatos)
        for nombre in self.bahias:
            bahia = self.bahias[nombre]
            if nombre in kw:
                bahia.kw = kw[nombre]
            else:
                bahia.kw = 0.0
        total = 0.0
        for nombre in kw:
            total += kw[nombre]
        self.total = round(total, 1)
        for nombre in self.bahias:
            bahia = self.bahias[nombre]
            if bahia.conectado and bahia.kw > 0:
                horas = dt_s * ACELERACION / 3600
                kwh_tick = bahia.kw * horas
                bahia.kwh += kwh_tick
                fraccion = 0.0
                if self.total > 0:
                    fraccion = self.solar / self.total
                    if fraccion > 1.0:
                        fraccion = 1.0
                bahia.kwh_solar += kwh_tick * fraccion
                bahia.seg_sim += dt_s * ACELERACION
                bahia.soc = bahia.soc + kwh_tick / BATERIA_KWH * 100
                if bahia.soc > 100.0:
                    bahia.soc = 100.0
                if bahia.soc >= 100 and not bahia.completa_avisada:
                    bahia.completa_avisada = True
                    eventos.append({"tipo": "carga_completa", "bahia": nombre})
        for nombre in self.bahias:
            bahia = self.bahias[nombre]
            if not bahia.conectado:
                bahia.estado = "LIBRE"
            elif bahia.pausada:
                bahia.estado = "PAUSADA"
            elif bahia.soc >= 100:
                bahia.estado = "COMPLETA"
            elif bahia.kw > 0:
                bahia.estado = "CARGANDO"
            else:
                bahia.estado = "ESPERANDO"
        limitado = False
        if self.temp >= TEMP_REDUCIR_C:
            limitado = True
        for nombre, orden, tope in candidatos:
            if self.bahias[nombre].kw < tope - 0.05:
                limitado = True
        if limitado:
            self.estado = "LIMITADO"
        else:
            self.estado = "NORMAL"
        return eventos

    def telemetria(self):
        """Diccionario listo para publicar por MQTT."""
        return {
            "sol": round(self.solar, 1),
            "edif": round(self.edificio, 1),
            "lim": round(self.limite, 1),
            "disp": round(self.disp, 1),
            "total": round(self.total, 1),
            "temp": round(self.temp, 1),
            "hum": round(self.hum, 1),
            "est": self.estado,
            "modo": self.modo,
            "A": self.bahias["A"].a_dict(),
            "B": self.bahias["B"].a_dict(),
        }

    def lineas_lcd(self, pagina, sin_red):
        """Dos líneas de 16 caracteres para el LCD."""
        if pagina == 0:
            linea1 = _linea_bahia(self.bahias["A"])
            linea2 = _linea_bahia(self.bahias["B"])
        else:
            linea1 = "Sol{:.1f} Edif{:.1f}".format(self.solar, self.edificio)
            if self.estado == "FALLA":
                linea2 = "FALLA {}C".format(int(self.temp))
            else:
                linea2 = self.estado
            if sin_red:
                linea2 = linea2 + " *"
        return (_recortar(linea1), _recortar(linea2))

    def color_rgb(self):
        """(r, g, b, parpadeo) para el LED RGB."""
        if self.estado == "EMERGENCIA":
            return (1, 0, 0, True)
        if self.estado == "FALLA":
            return (1, 0, 0, False)
        if self.estado == "LIMITADO":
            return (1, 1, 0, False)
        for nombre in self.bahias:
            if self.bahias[nombre].estado == "CARGANDO":
                return (0, 1, 0, False)
        return (0, 0, 1, False)

    def patron_buzzer(self):
        """Patrón de sonido según el estado de la estación."""
        if self.estado == "EMERGENCIA":
            return "sirena"
        if self.estado == "FALLA":
            return "pitidos"
        return None
