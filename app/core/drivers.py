"""Drivers JDBC incluidos: se descargan de Maven Central (con SHA-256 fijado) a la carpeta drivers/.

Para añadir un motor nuevo basta una entrada en DRIVERS (y un preset en app/web/server.py).
Uso desde la terminal:  python -m app.core.drivers        (descarga los que falten)

Autor: Julio César García Hernández · https://www.linkedin.com/in/jcgarciahdz/
"""
from __future__ import annotations

import hashlib
import os
import re
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DRIVERS_DIR = ROOT / "drivers"
MAVEN_BASE = "https://repo1.maven.org/maven2"
MAX_UPLOAD_BYTES = 100 * 1024 * 1024


class DriverError(Exception):
    pass


@dataclass(frozen=True)
class Driver:
    id: str
    group: str
    artifact: str
    version: str
    sha256: str
    driver_class: str
    license: str

    @property
    def filename(self) -> str:
        return f"{self.artifact}-{self.version}.jar"

    @property
    def maven_path(self) -> str:
        return f"{self.group.replace('.', '/')}/{self.artifact}/{self.version}/{self.filename}"


DRIVERS: dict[str, Driver] = {d.id: d for d in (
    Driver("postgresql", "org.postgresql", "postgresql", "42.7.13",
           "6e0e4cc2d8cae902084f8a2b18728b073a6fd9d1f87c9d8bff8f298c18185b93",
           "org.postgresql.Driver", "BSD-2-Clause"),
    Driver("sqlserver", "com.microsoft.sqlserver", "mssql-jdbc", "13.4.0.jre11",
           "e36f5237c1267983e5b88dc2169f6b9d7e50eceec6dc1ca31018e3877e14af66",
           "com.microsoft.sqlserver.jdbc.SQLServerDriver", "MIT"),
)}


def get(driver_id: str) -> Driver:
    try:
        return DRIVERS[driver_id]
    except KeyError:
        raise DriverError(f"Motor sin driver incluido: {driver_id}") from None


def jar_path(driver_id: str) -> Path:
    d = get(driver_id)
    return DRIVERS_DIR / d.id / d.filename


def custom_dir() -> Path:
    return DRIVERS_DIR / "custom"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_installed(driver_id: str) -> bool:
    p = jar_path(driver_id)
    return p.is_file() and _sha256(p) == get(driver_id).sha256


def download(driver_id: str, base_url: str = MAVEN_BASE, timeout_s: int = 60) -> Path:
    """Descarga el .jar si falta o está corrupto; verifica el SHA-256 antes de dejarlo en su sitio."""
    d, dest = get(driver_id), jar_path(driver_id)
    if is_installed(driver_id):
        return dest
    url = f"{base_url.rstrip('/')}/{d.maven_path}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, suffix=".part")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out, urllib.request.urlopen(url, timeout=timeout_s) as resp:  # noqa: S310
            while chunk := resp.read(1 << 20):
                out.write(chunk)
        if _sha256(tmp) != d.sha256:
            raise DriverError(f"El archivo descargado de {url} no coincide con el SHA-256 esperado; se descartó.")
        tmp.chmod(0o644)
        tmp.replace(dest)
    except DriverError:
        raise
    except Exception as exc:  # red, DNS, permisos…
        raise DriverError(
            f"No se pudo descargar el driver {d.filename} desde Maven Central ({exc}). "
            f"Descárgalo manualmente de {MAVEN_BASE}/{d.maven_path} y colócalo en {dest}.") from exc
    finally:
        tmp.unlink(missing_ok=True)
    return dest


def ensure(driver_id: str) -> Path:
    return download(driver_id)


def save_custom(filename: str, data: bytes) -> Path:
    """Guarda un .jar subido por el usuario en drivers/custom/ (sin salirse de esa carpeta)."""
    name = Path(filename or "").name
    if not re.fullmatch(r"[\w.\-+]+\.jar", name):
        raise DriverError("El archivo debe llamarse algo.jar (solo letras, números, '.', '-', '_', '+').")
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise DriverError(f"El .jar está vacío o pesa más de {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    dest = custom_dir() / name
    custom_dir().mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=custom_dir(), suffix=".part")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        if not zipfile.is_zipfile(tmp):
            raise DriverError("El archivo no es un .jar válido (no es un ZIP).")
        tmp.chmod(0o644)
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest


def main() -> None:
    for driver_id in DRIVERS:
        was = is_installed(driver_id)
        path = download(driver_id)
        print(f"{'ya estaba' if was else 'descargado'}: {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
