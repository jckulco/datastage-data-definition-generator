"""Pruebas de la API HTTP con PostgreSQL real y cpdctl falso."""
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.web.server import app
from tests.conftest import PG_JAR
from tests.test_watsonx import KEY, PID, fake  # noqa: F401

client = TestClient(app)
pytestmark = pytest.mark.skipif(not PG_JAR.is_file(), reason="Falta el driver de PostgreSQL")


@pytest.fixture()
def sid(pg_url):
    # motor con driver incluido: el navegador ya no manda la ruta del .jar
    r = client.post("/api/connect", json={"engine": "postgresql", "url": pg_url, "user": "postgres"})
    assert r.status_code == 200, r.text
    yield r.json()["session_id"]
    client.post("/api/disconnect", json={"session_id": r.json()["session_id"]})


def test_connect_with_custom_jar_path(pg_url):
    r = client.post("/api/connect", json={"jar_paths": [str(PG_JAR)], "url": pg_url, "user": "postgres"})
    assert r.status_code == 200, r.text
    client.post("/api/disconnect", json={"session_id": r.json()["session_id"]})


def test_connect_unknown_engine_is_400():
    r = client.post("/api/connect", json={"engine": "oracle", "url": "jdbc:oracle:thin:@x"})
    assert r.status_code == 400 and "sin driver incluido" in r.json()["detail"]


def test_config_exposes_regions_and_presets():
    data = client.get("/api/config").json()
    assert {"ca-tor", "us-south"} <= {r["id"] for r in data["regions"]}
    presets = {p["id"]: p for p in data["presets"]}
    assert {"postgresql", "sqlserver", "custom"} <= set(presets)
    assert presets["postgresql"]["bundled"] and presets["postgresql"]["driver_ready"] is True
    assert not presets["custom"]["bundled"] and presets["custom"]["driver_ready"] is None
    assert all("driver_hint" not in p for p in data["presets"])   # ya no se expone ninguna ruta local


def test_inspect_driver():
    r = client.post("/api/driver/inspect", json={"path": str(PG_JAR)})
    assert r.json()["driver_classes"] == ["org.postgresql.Driver"]
    assert client.post("/api/driver/inspect", json={"path": "/no/existe.jar"}).status_code == 400


def test_connect_error_is_400_with_message():
    r = client.post("/api/connect", json={"jar_paths": ["/no/existe.jar"], "url": "jdbc:x"})
    assert r.status_code == 400 and "No existe el driver" in r.json()["detail"]


def test_browse_flow(sid):
    tables = client.get("/api/tables", params={"session_id": sid, "schema": "ventas"}).json()["tables"]
    assert "credito" in {t["name"] for t in tables}
    cols = client.get("/api/columns", params={"session_id": sid, "schema": "ventas", "table": "credito"}).json()
    by = {c["name"]: c for c in cols["columns"]}
    assert by["monto"]["ds_type"] == "DECIMAL" and by["monto"]["verified"]
    assert by["ts"]["verified"] is True
    assert by["libre"]["warning"]
    assert cols["ddl"].startswith("CREATE TABLE")


def test_preview_with_column_subset(sid):
    body = {"session_id": sid, "schema": "ventas", "table": "credito", "name": "mi dd", "columns": ["monto", "nss"]}
    dd = client.post("/api/preview", json=body).json()
    assert dd["metadata"]["name"] == "mi_dd"
    assert [c["name"] for c in dd["entity"]["data_asset"]["columns"]] == ["nss", "monto"]  # orden de la tabla


def test_preview_without_columns_selected_is_400(sid):
    body = {"session_id": sid, "schema": "ventas", "table": "credito", "name": "x", "columns": []}
    assert client.post("/api/preview", json=body).status_code == 400


def test_download_zip(sid):
    body = {"session_id": sid, "schema": "ventas", "table": "credito", "name": "credito"}
    r = client.post("/api/download", json=body)
    assert r.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        assert "data_definition/credito.json" in zf.namelist()
        assert json.loads(zf.read("data_definition/credito.json"))["metadata"]["asset_type"] == "data_definition"


def test_watsonx_test_and_import(sid, fake):
    creds = {"api_key": KEY, "project_id": PID, "region": "ca-tor"}
    assert client.post("/api/watsonx/test", json=creds).json() == {"ok": True, "existing": []}
    body = {"session_id": sid, "schema": "ventas", "table": "credito", "name": "credito", **creds}
    r = client.post("/api/watsonx/import", json=body).json()
    assert r["ok"] and r["verified"] and r["name"] == "credito"
    assert KEY not in json.dumps(r)


def test_watsonx_bad_project_id_is_400():
    r = client.post("/api/watsonx/test", json={"api_key": KEY, "project_id": "x", "region": "ca-tor"})
    assert r.status_code == 400 and "UUID" in r.json()["detail"]
