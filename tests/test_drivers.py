"""Drivers incluidos: descarga con verificación SHA-256 (servidor HTTP local) y subida de .jar propio."""
import hashlib
import http.server
import io
import threading
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.core import drivers
from app.web.server import app

client = TestClient(app)


def _jar_bytes(payload: str = "x") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("META-INF/services/java.sql.Driver", "com.acme.Driver\n")
        z.writestr("data.txt", payload)
    return buf.getvalue()


@pytest.fixture()
def sandbox(tmp_path, monkeypatch):
    """Redirige drivers/ a una carpeta temporal para no tocar los .jar reales."""
    monkeypatch.setattr(drivers, "DRIVERS_DIR", tmp_path / "drivers")
    return tmp_path / "drivers"


@pytest.fixture()
def maven_mirror(tmp_path):
    """Servidor HTTP local que imita Maven Central. Devuelve (url_base, contenido_por_ruta)."""
    files: dict[str, bytes] = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = files.get(self.path.lstrip("/"))
            if body is None:
                self.send_response(404); self.end_headers(); return
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", files
    srv.shutdown()


@pytest.fixture()
def fake_driver(monkeypatch):
    jar = _jar_bytes()
    d = drivers.Driver("fake", "com.acme", "fake-jdbc", "1.0", hashlib.sha256(jar).hexdigest(), "com.acme.Driver", "MIT")
    monkeypatch.setitem(drivers.DRIVERS, "fake", d)
    return d, jar


def test_registry_is_pinned_and_consistent():
    for d in drivers.DRIVERS.values():
        assert len(d.sha256) == 64 and d.maven_path.endswith(d.filename)
        assert d.maven_path.startswith(d.group.replace(".", "/"))
    assert drivers.get("postgresql").driver_class == "org.postgresql.Driver"
    assert drivers.get("sqlserver").driver_class == "com.microsoft.sqlserver.jdbc.SQLServerDriver"


def test_unknown_engine():
    with pytest.raises(drivers.DriverError, match="sin driver incluido"):
        drivers.get("oracle")


def test_download_verifies_and_is_idempotent(sandbox, maven_mirror, fake_driver):
    base, files = maven_mirror
    d, jar = fake_driver
    files[d.maven_path] = jar
    assert not drivers.is_installed("fake")
    path = drivers.download("fake", base_url=base)
    assert path.read_bytes() == jar and drivers.is_installed("fake")
    files.clear()                                  # sin servidor de archivos: no debe volver a descargar
    assert drivers.download("fake", base_url=base) == path
    assert not list(path.parent.glob("*.part"))


def test_download_rejects_tampered_file(sandbox, maven_mirror, fake_driver):
    base, files = maven_mirror
    d, _ = fake_driver
    files[d.maven_path] = _jar_bytes("manipulado")
    with pytest.raises(drivers.DriverError, match="SHA-256"):
        drivers.download("fake", base_url=base)
    assert not drivers.jar_path("fake").exists()
    assert not list(drivers.jar_path("fake").parent.glob("*.part"))


def test_download_repairs_corrupt_file(sandbox, maven_mirror, fake_driver):
    base, files = maven_mirror
    d, jar = fake_driver
    files[d.maven_path] = jar
    drivers.jar_path("fake").parent.mkdir(parents=True)
    drivers.jar_path("fake").write_bytes(b"corrupto")
    assert not drivers.is_installed("fake")
    drivers.download("fake", base_url=base)
    assert drivers.is_installed("fake")


def test_download_failure_message_has_manual_instructions(sandbox, maven_mirror, fake_driver):
    base, _ = maven_mirror                         # el servidor responde 404
    with pytest.raises(drivers.DriverError, match="manualmente"):
        drivers.download("fake", base_url=base)


def test_connect_downloads_missing_driver_error_is_readable(sandbox, monkeypatch):
    def boom(driver_id):
        raise drivers.DriverError("No se pudo descargar el driver x.jar desde Maven Central (sin red)")
    monkeypatch.setattr(drivers, "ensure", boom)
    r = client.post("/api/connect", json={"engine": "sqlserver", "url": "jdbc:sqlserver://x"})
    assert r.status_code == 400 and "Maven Central" in r.json()["detail"]


# ---- subida de .jar propio ----------------------------------------------------------------------

def test_upload_saves_in_custom_and_detects_class(sandbox):
    r = client.post("/api/driver/upload", params={"filename": "mi-driver.jar"}, content=_jar_bytes())
    assert r.status_code == 200, r.text
    assert r.json()["driver_classes"] == ["com.acme.Driver"]
    assert (sandbox / "custom" / "mi-driver.jar").is_file()


@pytest.mark.parametrize("name", ["../../evil.jar", "a/b.jar", "sin_extension", "x.jar.sh", "", "con espacio.jar"])
def test_upload_rejects_bad_names_and_never_escapes(sandbox, tmp_path, name):
    r = client.post("/api/driver/upload", params={"filename": name}, content=_jar_bytes())
    if name in ("../../evil.jar", "a/b.jar"):       # solo se usa el nombre base, siempre dentro de custom/
        assert r.status_code == 200
        assert not (tmp_path / "evil.jar").exists() and not (sandbox.parent.parent / "evil.jar").exists()
        assert (sandbox / "custom" / name.split("/")[-1]).is_file()
    else:
        assert r.status_code == 400


def test_upload_rejects_non_zip_and_empty(sandbox):
    assert client.post("/api/driver/upload", params={"filename": "x.jar"}, content=b"no soy un zip").status_code == 400
    assert client.post("/api/driver/upload", params={"filename": "x.jar"}, content=b"").status_code == 400
    assert not list((sandbox / "custom").glob("*")) if (sandbox / "custom").exists() else True


def test_upload_rejects_oversized(sandbox, monkeypatch):
    monkeypatch.setattr(drivers, "MAX_UPLOAD_BYTES", 10)
    r = client.post("/api/driver/upload", params={"filename": "x.jar"}, content=_jar_bytes())
    assert r.status_code == 400 and "pesa más" in r.json()["detail"]
