"""Configuración del puente VoltaGrid cargada desde el entorno (.env)."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]


def _bool(texto):
    """Convierte '1'/'true'/'si' en True."""
    return str(texto).strip().lower() in ("1", "true", "si", "sí", "yes", "on")


@dataclass(frozen=True)
class Config:
    """Parámetros de ejecución del puente."""

    emqx_host: str
    emqx_port: int
    emqx_usuario: str
    emqx_clave: str
    emqx_tls: bool
    prefijo_base: str
    dispositivo: str
    aio_usuario: str
    aio_clave: str
    db_ruta: str
    http_host: str
    http_puerto: int
    factor_co2: float
    tarifa: float
    aio_intervalo_s: int
    aio_max_min: int

    @property
    def adafruit_habilitado(self):
        """True si hay usuario y clave de Adafruit IO."""
        return bool(self.aio_usuario) and bool(self.aio_clave)

    def __repr__(self):
        """Representación sin exponer las claves."""
        return (
            "Config("
            f"emqx_host={self.emqx_host!r}, emqx_port={self.emqx_port!r}, "
            f"emqx_usuario={self.emqx_usuario!r}, emqx_clave='***', "
            f"emqx_tls={self.emqx_tls!r}, prefijo_base={self.prefijo_base!r}, "
            f"dispositivo={self.dispositivo!r}, aio_usuario={self.aio_usuario!r}, "
            f"aio_clave='***', db_ruta={self.db_ruta!r}, http_host={self.http_host!r}, "
            f"http_puerto={self.http_puerto!r}, factor_co2={self.factor_co2!r}, "
            f"tarifa={self.tarifa!r}, aio_intervalo_s={self.aio_intervalo_s!r}, "
            f"aio_max_min={self.aio_max_min!r})"
        )


def cargar(ruta_env=None):
    """Carga la configuración desde el .env del repo y el entorno."""
    ruta = Path(ruta_env) if ruta_env else RAIZ / ".env"
    load_dotenv(ruta, override=False)
    env = os.environ
    db_ruta = env.get("DB_RUTA", "datos/voltagrid.db")
    if not Path(db_ruta).is_absolute():
        db_ruta = str(RAIZ / db_ruta)
    return Config(
        emqx_host=env.get("EMQX_HOST", ""),
        emqx_port=int(env.get("EMQX_PORT", "8883")),
        emqx_usuario=env.get("EMQX_USUARIO", ""),
        emqx_clave=env.get("EMQX_CLAVE", ""),
        emqx_tls=_bool(env.get("EMQX_TLS", "1")),
        prefijo_base=env.get("PREFIJO_BASE", "voltagrid"),
        dispositivo=env.get("DISPOSITIVO", "est-01"),
        aio_usuario=env.get("AIO_USUARIO", ""),
        aio_clave=env.get("AIO_CLAVE", ""),
        db_ruta=db_ruta,
        http_host=env.get("HTTP_HOST", "127.0.0.1"),
        http_puerto=int(env.get("HTTP_PUERTO", "8080")),
        factor_co2=float(env.get("FACTOR_CO2", "0.4")),
        tarifa=float(env.get("TARIFA", "0.20")),
        aio_intervalo_s=int(env.get("AIO_INTERVALO_S", "20")),
        aio_max_min=int(env.get("AIO_MAX_MIN", "25")),
    )
