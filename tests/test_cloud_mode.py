"""Modo nube: configuración por entorno (fallo cerrado), token de acceso, recortes y caducidad de sesiones.

El modo local (sin variables) debe seguir exactamente igual: lo cubren el resto de las pruebas.
"""
import dataclasses

import pytest
from fastapi.testclient import TestClient

from app import settings
from app.core import jdbc
from app.web import server

TOKEN = "t0ken-de-prueba-largo-1234567890"


# ---- configuración -------------------------------------------------------------------------------

def test_defaults_are_local_and_open():
    s = settings.load({})
    assert (s.host, s.port, s.access_token) == ("127.0.0.1", 8000, "")
    assert not s.cloud_mode and not s.auth_required and s.allow_custom_jars and s.session_ttl_s == 1800


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "[::1]", "127.0.0.5"])
def test_loopback_hosts_need_no_token(host):
    s = settings.load({"APP_HOST": host})
    assert not s.cloud_mode


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.1.10", "mi-servidor.example.com"])
def test_public_host_without_token_refuses_to_start(host):
    with pytest.raises(settings.SettingsError, match="APP_ACCESS_TOKEN"):
        settings.load({"APP_HOST": host})


def test_public_host_with_token_starts_and_trims_custom_jars():
    s = settings.load({"APP_HOST": "0.0.0.0", "PORT": "8080", "APP_ACCESS_TOKEN": TOKEN})
    assert s.cloud_mode and s.auth_required and s.port == 8080
    assert s.allow_custom_jars is False                      # por defecto desactivado en la nube


def test_custom_jars_can_be_enabled_explicitly_in_cloud():
    s = settings.load({"APP_HOST": "0.0.0.0", "APP_ACCESS_TOKEN": TOKEN, "ALLOW_CUSTOM_JARS": "true"})
    assert s.allow_custom_jars is True


def test_custom_jars_can_be_disabled_locally():
    assert settings.load({"ALLOW_CUSTOM_JARS": "no"}).allow_custom_jars is False


def test_token_can_protect_local_mode_too():
    s = settings.load({"APP_ACCESS_TOKEN": TOKEN})
    assert s.auth_required and not s.cloud_mode and s.allow_custom_jars


@pytest.mark.parametrize("env,msg", [
    ({"APP_ACCESS_TOKEN": "corto"}, "muy corto"),
    ({"PORT": "abc"}, "PORT debe ser un número"),
    ({"PORT": "70000"}, "fuera de rango"),
    ({"ALLOW_CUSTOM_JARS": "quizá"}, "true o false"),
    ({"SESSION_TTL_MIN": "0"}, "mayor que 0"),
    ({"SESSION_TTL_MIN": "x"}, "SESSION_TTL_MIN debe ser un número"),
])
def test_invalid_values_are_rejected_with_a_clear_message(env, msg):
    with pytest.raises(settings.SettingsError, match=msg):
        settings.load(env)


def test_token_check_is_exact_and_handles_missing():
    s = settings.load({"APP_ACCESS_TOKEN": TOKEN})
    assert s.check_token(TOKEN)
    assert not s.check_token(TOKEN + "x") and not s.check_token("") and not s.check_token(None)
    assert settings.load({}).check_token(None)               # sin token configurado, todo pasa


def test_run_py_exits_cleanly_on_bad_config(monkeypatch):
    import runpy
    monkeypatch.setenv("APP_HOST", "0.0.0.0")
    monkeypatch.delenv("APP_ACCESS_TOKEN", raising=False)
    with pytest.raises(SystemExit) as e:
        runpy.run_path(str(server.ROOT / "run.py"), run_name="__main__")
    assert "Configuración inválida" in str(e.value) and "APP_ACCESS_TOKEN" in str(e.value)


# ---- middleware de token y recortes ---------------------------------------------------------------

@pytest.fixture()
def cloud(monkeypatch):
    s = dataclasses.replace(settings.load({}), host="0.0.0.0", access_token=TOKEN, allow_custom_jars=False)
    monkeypatch.setattr(server, "SETTINGS", s)
    return TestClient(server.app)


def _h(token=TOKEN):
    return {"Authorization": f"Bearer {token}"}


def test_api_requires_token(cloud):
    for method, path in [("get", "/api/config"), ("get", "/api/tables?session_id=x"),
                         ("post", "/api/connect"), ("get", "/api/docs"), ("get", "/api/openapi.json")]:
        r = getattr(cloud, method)(path)
        assert r.status_code == 401, path
        assert r.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("header", ["Bearer mal-token-xxxxxxxxxxxxxxxx", "Basic " + TOKEN, TOKEN, "Bearer "])
def test_wrong_or_malformed_token_is_401(cloud, header):
    assert cloud.get("/api/config", headers={"Authorization": header}).status_code == 401


def test_token_in_query_string_is_not_accepted(cloud):
    assert cloud.get(f"/api/config?token={TOKEN}").status_code == 401


def test_valid_token_gets_through(cloud):
    r = cloud.get("/api/config", headers=_h())
    assert r.status_code == 200 and r.json()["allow_custom_jars"] is False


def test_access_endpoint_is_public_and_reports_state(cloud):
    assert cloud.get("/api/access").json() == {"auth_required": True, "authorized": False}
    assert cloud.get("/api/access", headers=_h("incorrecto-incorrecto-1")).json()["authorized"] is False
    assert cloud.get("/api/access", headers=_h()).json() == {"auth_required": True, "authorized": True}


def test_static_frontend_stays_public_so_the_login_can_load(cloud):
    # el HTML/JS no contiene datos; lo protegido es /api/*
    assert cloud.get("/").status_code in (200, 404)         # 404 si no se compiló frontend/dist
    assert cloud.get("/").status_code != 401


def test_cloud_hides_custom_preset_and_blocks_custom_jar_routes(cloud):
    presets = {p["id"] for p in cloud.get("/api/config", headers=_h()).json()["presets"]}
    assert presets == {"postgresql", "sqlserver"}
    r = cloud.post("/api/driver/upload", params={"filename": "x.jar"}, content=b"PK", headers=_h())
    assert r.status_code == 403 and "drivers incluidos" in r.json()["detail"]
    assert cloud.post("/api/driver/inspect", json={"path": "/etc/passwd"}, headers=_h()).status_code == 403
    r = cloud.post("/api/connect", json={"jar_paths": ["/tmp/x.jar"], "url": "jdbc:x"}, headers=_h())
    assert r.status_code == 403
    r = cloud.post("/api/connect", json={"engine": "custom", "jar_paths": ["/tmp/x.jar"], "url": "jdbc:x"}, headers=_h())
    assert r.status_code == 403


def test_cloud_still_allows_bundled_engines(cloud, monkeypatch):
    from app.core import drivers
    monkeypatch.setattr(drivers, "ensure", lambda e: (_ for _ in ()).throw(drivers.DriverError("sin red")))
    r = cloud.post("/api/connect", json={"engine": "postgresql", "url": "jdbc:postgresql://x/y"}, headers=_h())
    assert r.status_code == 400 and "sin red" in r.json()["detail"]      # llegó a intentar el driver incluido


def test_local_mode_has_no_auth_and_keeps_custom_jars():
    c = TestClient(server.app)                               # SETTINGS por defecto del proceso de pruebas
    assert c.get("/api/access").json() == {"auth_required": False, "authorized": True}
    data = c.get("/api/config").json()
    assert data["allow_custom_jars"] is True and "custom" in {p["id"] for p in data["presets"]}


# ---- caducidad de sesiones -----------------------------------------------------------------------

class _Conn:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


def _add(sid, last_used):
    s = jdbc.Session(id=sid, url="jdbc:x", driver_class="x", connection=_Conn(), last_used=last_used)
    jdbc._sessions[sid] = s
    return s


@pytest.fixture()
def clean_sessions():
    jdbc._sessions.clear()
    yield
    jdbc._sessions.clear()


def test_idle_sessions_are_closed_and_active_ones_kept(clean_sessions):
    old, fresh = _add("old", 0.0), _add("fresh", 995.0)
    assert jdbc.close_idle_sessions(max_idle_s=60, now=1000.0) == 1
    assert old.connection.closed and not fresh.connection.closed
    assert "old" not in jdbc._sessions and "fresh" in jdbc._sessions


def test_session_in_use_is_not_closed(clean_sessions):
    busy = _add("busy", 0.0)
    with busy.lock:                                          # una operación en curso
        assert jdbc.close_idle_sessions(max_idle_s=60, now=1000.0) == 0
    assert not busy.connection.closed
    assert jdbc.close_idle_sessions(max_idle_s=60, now=1000.0) == 1


def test_using_a_session_refreshes_its_idle_clock(clean_sessions):
    s = _add("s", 0.0)
    jdbc.get_session("s")
    assert s.last_used > 0.0
    assert jdbc.close_idle_sessions(max_idle_s=60) == 0


def test_expired_session_gives_the_same_readable_error(clean_sessions):
    _add("x", 0.0)
    jdbc.close_idle_sessions(max_idle_s=1, now=100.0)
    with pytest.raises(jdbc.JdbcError, match="expiró"):
        jdbc.get_session("x")


def test_shutdown_closes_every_connection(clean_sessions):
    a, b = _add("a", 1.0), _add("b", 2.0)
    assert jdbc.close_all_sessions() == 2
    assert a.connection.closed and b.connection.closed and not jdbc._sessions


def test_app_lifespan_closes_connections_on_shutdown(clean_sessions):
    s = _add("live", 1.0)
    with TestClient(server.app):                             # entra y sale del lifespan (apagado ordenado)
        assert "live" in jdbc._sessions
    assert s.connection.closed and not jdbc._sessions
