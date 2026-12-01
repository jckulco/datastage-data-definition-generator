"""Fixtures compartidas: PostgreSQL embebido (binarios de pgserver, por TCP)."""
import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import pytest

from app.core import drivers


def _bundled_pg_jar() -> Path:
    """Driver incluido (se descarga de Maven Central si falta). Si no hay red, la ruta no existe y las pruebas se omiten."""
    try:
        return drivers.download("postgresql")
    except drivers.DriverError:
        return drivers.jar_path("postgresql")


PG_JAR = Path(os.environ["PG_JDBC_JAR"]).expanduser() if os.environ.get("PG_JDBC_JAR") else _bundled_pg_jar()


def _pgserver():
    return pytest.importorskip("pgserver")


SETUP_SQL = """
CREATE SCHEMA ventas;
CREATE TABLE ventas.credito (
    num_credito BIGINT PRIMARY KEY, nss VARCHAR(15), nombre TEXT NOT NULL, producto_id INTEGER,
    fecha DATE, monto NUMERIC(14,2), tasa NUMERIC(5,2), ts TIMESTAMP, activo BOOLEAN,
    token UUID, datos JSONB, libre NUMERIC);
COMMENT ON COLUMN ventas.credito.nss IS 'Número de seguridad social';
CREATE TABLE ventas.compuesta (a INT, b INT, c TEXT, PRIMARY KEY (b, a));
CREATE VIEW ventas.v_credito AS SELECT num_credito, monto FROM ventas.credito;
CREATE TABLE ventas."Tabla_Rara" ("Col A" INT);
CREATE TABLE ventas.ab_c (x INT);
CREATE TABLE ventas."a_b_c" (y INT);
"""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def pg_url(tmp_path_factory):
    _pgserver()
    bindir = Path(_pgserver().__file__).parent / "pginstall" / "bin"
    data = tmp_path_factory.mktemp("pgdata") / "d"
    subprocess.run([bindir / "initdb", "-D", data, "-U", "postgres", "--auth=trust", "-E", "UTF8"],
                   check=True, capture_output=True)
    port = _free_port()
    sockdir = Path(tempfile.mkdtemp(prefix="pg", dir="/tmp"))  # ruta corta: límite de sockets Unix en macOS
    logfile = sockdir / "log"
    proc = subprocess.Popen([bindir / "postgres", "-D", data, "-p", str(port), "-h", "127.0.0.1",
                             "-k", str(sockdir)], stdout=logfile.open("w"), stderr=subprocess.STDOUT)
    for _ in range(100):
        if subprocess.run([bindir / "pg_isready", "-h", "127.0.0.1", "-p", str(port), "-U", "postgres"],
                          capture_output=True).returncode == 0:
            break
        time.sleep(0.2)
    else:
        proc.kill()
        pytest.fail("PostgreSQL embebido no arrancó:\n" + logfile.read_text()[-800:])
    subprocess.run([bindir / "psql", "-h", "127.0.0.1", "-p", str(port), "-U", "postgres", "-v", "ON_ERROR_STOP=1",
                    "-c", SETUP_SQL], check=True, capture_output=True)
    yield f"jdbc:postgresql://127.0.0.1:{port}/postgres"
    proc.terminate()
    proc.wait(10)
    shutil.rmtree(sockdir, ignore_errors=True)


