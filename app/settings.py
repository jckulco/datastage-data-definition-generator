"""Configuración por variables de entorno: modo local (por defecto) y modo nube (Code Engine, contenedores).

Sin variables, la app corre como siempre: solo en 127.0.0.1:8000, sin autenticación.
Si escucha en una interfaz que no es de loopback (p. ej. 0.0.0.0 en un contenedor) EXIGE un token de acceso:
se niega a arrancar sin él, para no publicar por accidente una app sin autenticación.

  APP_HOST           interfaz donde escucha (por defecto 127.0.0.1)
  PORT               puerto (por defecto 8000; Code Engine lo inyecta, normalmente 8080)
  APP_ACCESS_TOKEN   token de acceso a /api/* (obligatorio si APP_HOST no es loopback; mínimo 16 caracteres)
  ALLOW_CUSTOM_JARS  true/false: permitir "Otro (cargar driver .jar)" (por defecto true en local, false en nube)
  SESSION_TTL_MIN    minutos de inactividad antes de cerrar una conexión JDBC (por defecto 30)

Autor: Julio César García Hernández · https://www.linkedin.com/in/jcgarciahdz/
"""
from __future__ import annotations

import hmac
import ipaddress
import os
from dataclasses import dataclass

MIN_TOKEN_LEN = 16
_TRUE = {"1", "true", "yes", "si", "sí", "on"}
_FALSE = {"0", "false", "no", "off"}


class SettingsError(Exception):
    """Configuración inválida o insegura; el mensaje dice cómo corregirla."""


def is_loopback(host: str) -> bool:
    host = (host or "").strip().lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def _flag(raw: str | None, default: bool, name: str) -> bool:
    if raw is None or raw.strip() == "":
        return default
    value = raw.strip().lower()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise SettingsError(f"{name} debe ser true o false (recibido: {raw!r}).")


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8000
    access_token: str = ""
    allow_custom_jars: bool = True
    session_ttl_s: int = 30 * 60

    @property
    def cloud_mode(self) -> bool:
        """Modo nube = escucha fuera de loopback (hay que proteger y recortar)."""
        return not is_loopback(self.host)

    @property
    def auth_required(self) -> bool:
        return bool(self.access_token)

    def check_token(self, candidate: str | None) -> bool:
        """Comparación en tiempo constante."""
        if not self.access_token:
            return True
        return hmac.compare_digest((candidate or "").encode(), self.access_token.encode())


def load(env: dict[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env
    host = (env.get("APP_HOST") or "127.0.0.1").strip()
    try:
        port = int((env.get("PORT") or "8000").strip())
    except ValueError:
        raise SettingsError(f"PORT debe ser un número (recibido: {env.get('PORT')!r}).") from None
    if not 1 <= port <= 65535:
        raise SettingsError(f"PORT fuera de rango: {port}.")

    token = (env.get("APP_ACCESS_TOKEN") or "").strip()
    if token and len(token) < MIN_TOKEN_LEN:
        raise SettingsError(f"APP_ACCESS_TOKEN es muy corto: usa al menos {MIN_TOKEN_LEN} caracteres.")

    cloud = not is_loopback(host)
    if cloud and not token:
        raise SettingsError(
            f"APP_HOST={host} expone la app fuera de este equipo y no hay APP_ACCESS_TOKEN: se niega a arrancar sin "
            f"autenticación. Define APP_ACCESS_TOKEN (mínimo {MIN_TOKEN_LEN} caracteres, p. ej. "
            "`python -c \"import secrets; print(secrets.token_urlsafe(32))\"`) o usa APP_HOST=127.0.0.1.")

    allow_jars = _flag(env.get("ALLOW_CUSTOM_JARS"), default=not cloud, name="ALLOW_CUSTOM_JARS")
    try:
        ttl_min = float((env.get("SESSION_TTL_MIN") or "30").strip())
    except ValueError:
        raise SettingsError(f"SESSION_TTL_MIN debe ser un número (recibido: {env.get('SESSION_TTL_MIN')!r}).") from None
    if ttl_min <= 0:
        raise SettingsError("SESSION_TTL_MIN debe ser mayor que 0.")

    return Settings(host=host, port=port, access_token=token, allow_custom_jars=allow_jars,
                    session_ttl_s=int(ttl_min * 60))
