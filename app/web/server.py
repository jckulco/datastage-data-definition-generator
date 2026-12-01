"""API web local: conexión JDBC, exploración de tablas y envío a watsonx.

Autor: Julio César García Hernández · https://www.linkedin.com/in/jcgarciahdz/
"""
from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import settings as settings_mod
from ..core import datadef, drivers, jdbc, watsonx

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "frontend" / "dist"

# Plantillas de URL por motor. {host}, {port}, {db} se rellenan en el frontend.
# Los motores con "bundled": True usan el driver de app/core/drivers.py (carpeta drivers/); "custom" pide un .jar.
PRESETS = [
    {"id": "postgresql", "label": "PostgreSQL", "url": "jdbc:postgresql://{host}:{port}/{db}", "port": "5432",
     "bundled": True},
    {"id": "sqlserver", "label": "Microsoft SQL Server",
     "url": "jdbc:sqlserver://{host}:{port};databaseName={db};encrypt=true;trustServerCertificate=true",
     "port": "1433", "bundled": True},
    {"id": "custom", "label": "Otro (cargar driver .jar)", "url": "", "port": "", "bundled": False},
]

# Se carga al importar: en local no exige nada; con APP_HOST público exige APP_ACCESS_TOKEN (ver app/settings.py).
SETTINGS = settings_mod.load()
_PUBLIC_API = {"/api/access"}      # accesible sin token: dice si hace falta uno y valida el que se envíe
CLEANUP_INTERVAL_S = 60


@contextlib.asynccontextmanager
async def _lifespan(_: FastAPI):
    async def sweeper():
        while True:
            await asyncio.sleep(CLEANUP_INTERVAL_S)
            jdbc.close_idle_sessions(SETTINGS.session_ttl_s)

    task = asyncio.create_task(sweeper())
    try:
        yield
    finally:
        task.cancel()
        jdbc.close_all_sessions()      # apagado ordenado (SIGTERM): no deja conexiones abiertas a las bases


app = FastAPI(
    title="DataStage Data Definition Generator",
    contact={"name": "Julio César García Hernández", "url": "https://www.linkedin.com/in/jcgarciahdz/"},
    docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=_lifespan,
)


def _bearer(request: Request) -> str | None:
    value = request.headers.get("authorization", "")
    return value[7:].strip() if value.lower().startswith("bearer ") else None


@app.middleware("http")
async def require_token(request: Request, call_next):
    """Si hay APP_ACCESS_TOKEN, toda /api/* (incluida la documentación) exige `Authorization: Bearer <token>`."""
    path = request.url.path
    if SETTINGS.auth_required and path.startswith("/api/") and path not in _PUBLIC_API:
        if not SETTINGS.check_token(_bearer(request)):
            return JSONResponse({"detail": "Acceso no autorizado: falta el token de acceso o es incorrecto."},
                                status_code=401, headers={"WWW-Authenticate": "Bearer"})
    return await call_next(request)


def _fail(exc: Exception, status: int = 400):
    raise HTTPException(status_code=status, detail=str(exc))


def _require_custom_jars():
    if not SETTINGS.allow_custom_jars:
        raise HTTPException(403, "Este servidor solo permite los drivers incluidos (ALLOW_CUSTOM_JARS está desactivado).")


class ConnectBody(BaseModel):
    engine: str | None = None          # motor con driver incluido (postgresql, sqlserver…)
    jar_paths: list[str] = []          # solo para "Otro": .jar propio
    url: str
    user: str = ""
    password: str = ""
    driver_class: str | None = None


class ColumnRef(BaseModel):
    session_id: str
    schema_name: str | None = Field(default=None, alias="schema")
    table: str


class BuildBody(ColumnRef):
    name: str
    columns: list[str] | None = None  # None = todas
    description: str = ""


class ImportBody(BuildBody):
    api_key: str
    project_id: str
    region: str
    conflict: str = "skip"


class WatsonxBody(BaseModel):
    api_key: str
    project_id: str
    region: str


@app.get("/api/access")
def access(request: Request):
    """Público. Indica si el servidor pide token y si el que llegó (si llegó) es válido."""
    return {"auth_required": SETTINGS.auth_required,
            "authorized": SETTINGS.check_token(_bearer(request)) if SETTINGS.auth_required else True}


@app.get("/api/config")
def config():
    presets = [p for p in PRESETS if p["bundled"] or SETTINGS.allow_custom_jars]
    return {
        "presets": [{**p, "driver_ready": drivers.is_installed(p["id"]) if p["bundled"] else None} for p in presets],
        "regions": [{"id": k, "label": v} for k, v in watsonx.REGIONS.items()],
        "conflict_modes": list(watsonx.CONFLICT_MODES),
        "cpdctl_found": watsonx.find_cpdctl() is not None,
        "allow_custom_jars": SETTINGS.allow_custom_jars,
    }


@app.post("/api/driver/inspect")
def inspect_driver(body: dict):
    _require_custom_jars()
    path = str(body.get("path", "")).strip()
    p = Path(path).expanduser()
    if not p.is_file():
        raise HTTPException(400, f"No existe el archivo: {path}")
    return {"driver_classes": jdbc.detect_driver_classes(p)}


@app.post("/api/driver/upload")
async def upload_driver(request: Request, filename: str):
    """Recibe un .jar (cuerpo binario) y lo guarda en drivers/custom/."""
    _require_custom_jars()
    try:
        path = drivers.save_custom(filename, await request.body())
    except drivers.DriverError as exc:
        _fail(exc)
    return {"path": str(path), "driver_classes": jdbc.detect_driver_classes(path)}


@app.post("/api/connect")
def connect(body: ConnectBody):
    try:
        jar_paths, driver_class = body.jar_paths, body.driver_class
        if body.engine and body.engine != "custom":
            jar_paths = [str(drivers.ensure(body.engine))]   # descarga de Maven Central si falta
            driver_class = drivers.get(body.engine).driver_class
        else:
            _require_custom_jars()                            # .jar propio por ruta: solo si se permite
        s = jdbc.connect(jar_paths, body.url, body.user, body.password, driver_class)
        return {"session_id": s.id, "product": s.product, "catalog": s.catalog,
                "schemas": jdbc.list_schemas(s.id)}
    except (jdbc.JdbcError, drivers.DriverError) as exc:
        _fail(exc)


@app.post("/api/disconnect")
def disconnect(body: dict):
    jdbc.disconnect(str(body.get("session_id", "")))
    return {"ok": True}


@app.get("/api/tables")
def tables(session_id: str, schema: str | None = None):
    try:
        return {"tables": jdbc.list_tables(session_id, schema)}
    except jdbc.JdbcError as exc:
        _fail(exc)


def _columns_payload(session_id: str, schema: str | None, table: str):
    cols = jdbc.get_columns(session_id, schema, table)
    out = []
    for c in cols:
        m = datadef.mapped_type_of(c)
        out.append({"name": c.name, "source_type": c.type_name, "size": c.size, "scale": c.scale,
                    "nullable": c.nullable, "primary_key": c.primary_key,
                    "ds_type": m.ds_type, "ds_length": m.length, "ds_scale": m.scale,
                    "verified": m.verified, "warning": m.warning})
    return cols, out


@app.get("/api/columns")
def columns(session_id: str, table: str, schema: str | None = None):
    try:
        cols, out = _columns_payload(session_id, schema, table)
        return {"columns": out, "ddl": jdbc.render_ddl(schema, table, cols)}
    except jdbc.JdbcError as exc:
        _fail(exc)


def _build(body: BuildBody):
    cols = jdbc.get_columns(body.session_id, body.schema_name, body.table)
    if body.columns is not None:
        wanted = set(body.columns)
        cols = [c for c in cols if c.name in wanted]
    return datadef.build_data_definition(body.name, cols, body.description)


@app.post("/api/preview")
def preview(body: BuildBody):
    try:
        return _build(body)
    except (jdbc.JdbcError, ValueError) as exc:
        _fail(exc)


@app.post("/api/download")
def download(body: BuildBody):
    try:
        dd = _build(body)
    except (jdbc.JdbcError, ValueError) as exc:
        _fail(exc)
    name = dd["metadata"]["name"]
    return Response(datadef.build_zip([dd]), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}.zip"'})


@app.post("/api/watsonx/test")
def watsonx_test(body: WatsonxBody):
    try:
        existing = watsonx.test_connection(body.api_key, body.project_id, body.region)
        return {"ok": True, "existing": existing}
    except watsonx.WatsonxError as exc:
        _fail(exc)


@app.post("/api/watsonx/import")
def watsonx_import(body: ImportBody):
    try:
        dd = _build(body)
        zip_bytes = datadef.build_zip([dd], project_id=body.project_id.strip())
        res = watsonx.import_zip(body.api_key, body.project_id, body.region, zip_bytes,
                                 [dd["metadata"]["name"]], body.conflict)
        return {"ok": res.ok, "summary": res.summary, "log": res.log, "verified": res.verified,
                "name": dd["metadata"]["name"]}
    except (jdbc.JdbcError, watsonx.WatsonxError, ValueError) as exc:
        _fail(exc)


if STATIC.is_dir():
    app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        target = (STATIC / path).resolve()
        if path and target.is_file() and STATIC in target.parents:
            return FileResponse(target)
        return FileResponse(STATIC / "index.html")
