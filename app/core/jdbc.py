"""Conexión JDBC desde Python (JPype) y lectura de metadatos de tablas.

Los drivers se cargan con un URLClassLoader y se invoca Driver.connect()
directamente, de modo que se pueden cargar jars nuevos sin reiniciar la JVM.

Autor: Julio César García Hernández · https://www.linkedin.com/in/jcgarciahdz/
"""
from __future__ import annotations

import threading
import time
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import jpype
import jpype.imports  # noqa: F401  (habilita imports java.*)

from .models import ColumnMeta
from .type_mapping import map_type

_jvm_lock = threading.Lock()


class JdbcError(Exception):
    """Error legible para mostrar al usuario."""


def _ensure_jvm() -> None:
    with _jvm_lock:
        if not jpype.isJVMStarted():
            try:
                jpype.startJVM()
            except Exception as exc:  # JVM no encontrada, etc.
                raise JdbcError(f"No se pudo iniciar la JVM: {exc}. ¿Está instalado Java 11+?") from exc


def detect_driver_classes(jar_path: str | Path) -> list[str]:
    """Clases Driver declaradas en META-INF/services/java.sql.Driver."""
    try:
        with zipfile.ZipFile(jar_path) as zf:
            raw = zf.read("META-INF/services/java.sql.Driver").decode("utf-8", "replace")
    except (KeyError, FileNotFoundError, zipfile.BadZipFile):
        return []
    classes = []
    for line in raw.splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            classes.append(line)
    return classes


@dataclass
class Session:
    id: str
    url: str
    driver_class: str
    connection: object
    product: str = ""
    catalog: str | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)
    last_used: float = field(default_factory=time.monotonic)


_sessions: dict[str, Session] = {}


def connect(jar_paths: list[str], url: str, user: str = "", password: str = "",
            driver_class: str | None = None, timeout_s: int = 15) -> Session:
    _ensure_jvm()
    jars = [Path(p).expanduser() for p in jar_paths if p.strip()]
    if not jars:
        raise JdbcError("Indica al menos un archivo .jar del driver JDBC.")
    for jar in jars:
        if not jar.is_file():
            raise JdbcError(f"No existe el driver: {jar}")

    if not driver_class:
        for jar in jars:
            found = detect_driver_classes(jar)
            if found:
                driver_class = found[0]
                break
    if not driver_class:
        raise JdbcError("No se detectó la clase del driver en el .jar. Indícala manualmente.")

    from java.io import File  # type: ignore
    from java.lang import Class, Thread  # type: ignore
    from java.net import URL, URLClassLoader  # type: ignore
    from java.util import Properties  # type: ignore

    try:
        urls = jpype.JArray(URL)([File(str(j.resolve())).toURI().toURL() for j in jars])
        loader = URLClassLoader(urls, Thread.currentThread().getContextClassLoader())
        driver = Class.forName(driver_class, True, loader).getDeclaredConstructor().newInstance()
        props = Properties()
        if user:
            props.setProperty("user", user)
        if password:
            props.setProperty("password", password)
        # Algunos drivers respetan loginTimeout vía propiedades; el resto usa su valor por defecto
        props.setProperty("loginTimeout", str(timeout_s))
        conn = driver.connect(url, props)
    except jpype.JException as exc:
        raise JdbcError(_clean_java_error(exc)) from exc
    if conn is None:
        raise JdbcError(f"El driver {driver_class} no acepta la URL: {url}")

    md = conn.getMetaData()
    session = Session(
        id=uuid.uuid4().hex,
        url=url,
        driver_class=driver_class,
        connection=conn,
        product=f"{md.getDatabaseProductName()} {md.getDatabaseProductVersion()}".strip(),
        catalog=_s(conn.getCatalog()),
    )
    _sessions[session.id] = session
    return session


def get_session(session_id: str) -> Session:
    try:
        session = _sessions[session_id]
    except KeyError:
        raise JdbcError("La conexión expiró o no existe. Vuelve a conectarte.") from None
    session.last_used = time.monotonic()
    return session


def disconnect(session_id: str) -> None:
    session = _sessions.pop(session_id, None)
    if session:
        try:
            session.connection.close()
        except jpype.JException:
            pass


def close_idle_sessions(max_idle_s: float, now: float | None = None) -> int:
    """Cierra las conexiones sin uso en `max_idle_s` segundos. Omite las que están en uso. Devuelve cuántas cerró."""
    now = time.monotonic() if now is None else now
    closed = 0
    for sid, session in list(_sessions.items()):
        if now - session.last_used < max_idle_s:
            continue
        if not session.lock.acquire(blocking=False):   # hay una operación en curso: no la interrumpimos
            continue
        try:
            disconnect(sid)
            closed += 1
        finally:
            session.lock.release()
    return closed


def close_all_sessions() -> int:
    ids = list(_sessions)
    for sid in ids:
        disconnect(sid)
    return len(ids)


def _clean_java_error(exc: Exception) -> str:
    msg = str(exc).strip() or exc.__class__.__name__
    # Quita el prefijo de clase Java para que el mensaje sea legible
    for prefix in ("java.sql.SQLException: ", "org.postgresql.util.PSQLException: ",
                   "com.microsoft.sqlserver.jdbc.SQLServerException: "):
        if msg.startswith(prefix):
            msg = msg[len(prefix):]
    return msg


def _s(value) -> str | None:
    return None if value is None else str(value)


def _escape_like(md, value: str) -> str:
    esc = _s(md.getSearchStringEscape()) or "\\"
    for ch in (esc, "%", "_"):
        value = value.replace(ch, esc + ch)
    return value


def list_schemas(session_id: str) -> list[str]:
    session = get_session(session_id)
    try:
        with session.lock:
            md = session.connection.getMetaData()
            rs = md.getSchemas()
            schemas = []
            while rs.next():
                schemas.append(str(rs.getString("TABLE_SCHEM")))
            rs.close()
    except jpype.JException as exc:
        raise JdbcError(_clean_java_error(exc)) from exc
    return sorted(schemas, key=str.lower)


def list_tables(session_id: str, schema: str | None) -> list[dict]:
    session = get_session(session_id)
    try:
        with session.lock:
            md = session.connection.getMetaData()
            types = jpype.JArray(jpype.JString)(["TABLE", "VIEW"])
            pattern = _escape_like(md, schema) if schema else None
            rs = md.getTables(session.catalog, pattern, "%", types)
            tables = []
            while rs.next():
                tbl_schema = _s(rs.getString("TABLE_SCHEM"))
                if schema and tbl_schema != schema:  # el patrón LIKE puede ser más amplio
                    continue
                tables.append({"schema": tbl_schema, "name": str(rs.getString("TABLE_NAME")),
                               "type": str(rs.getString("TABLE_TYPE"))})
            rs.close()
    except jpype.JException as exc:
        raise JdbcError(_clean_java_error(exc)) from exc
    return sorted(tables, key=lambda t: (t["schema"] or "", t["name"].lower()))


def get_columns(session_id: str, schema: str | None, table: str) -> list[ColumnMeta]:
    session = get_session(session_id)
    try:
        with session.lock:
            md = session.connection.getMetaData()
            schema_p = _escape_like(md, schema) if schema else None
            table_p = _escape_like(md, table)

            pks: dict[str, int] = {}
            rs = md.getPrimaryKeys(session.catalog, schema, table)
            while rs.next():
                pks[str(rs.getString("COLUMN_NAME"))] = int(rs.getShort("KEY_SEQ"))
            rs.close()

            cols: list[ColumnMeta] = []
            rs = md.getColumns(session.catalog, schema_p, table_p, "%")
            while rs.next():
                if _s(rs.getString("TABLE_NAME")) != table:
                    continue
                if schema and _s(rs.getString("TABLE_SCHEM")) != schema:
                    continue
                name = str(rs.getString("COLUMN_NAME"))
                cols.append(ColumnMeta(
                    name=name,
                    jdbc_type=int(rs.getInt("DATA_TYPE")),
                    type_name=str(rs.getString("TYPE_NAME")),
                    size=int(rs.getInt("COLUMN_SIZE")),
                    scale=int(rs.getInt("DECIMAL_DIGITS")),
                    nullable=int(rs.getInt("NULLABLE")) != 0,  # columnNoNulls = 0
                    primary_key=name in pks,
                    pk_seq=pks.get(name, 0),
                    ordinal=int(rs.getInt("ORDINAL_POSITION")),
                    remarks=_s(rs.getString("REMARKS")) or "",
                    default=_s(rs.getString("COLUMN_DEF")),
                ))
            rs.close()
    except jpype.JException as exc:
        raise JdbcError(_clean_java_error(exc)) from exc
    if not cols:
        raise JdbcError(f"No se encontraron columnas para {schema + '.' if schema else ''}{table}.")
    return sorted(cols, key=lambda c: c.ordinal)


def render_ddl(schema: str | None, table: str, columns: list[ColumnMeta]) -> str:
    """CREATE TABLE reconstruido a partir de los metadatos JDBC.

    No es el DDL original del motor (JDBC no lo expone de forma estándar):
    se arma con los nombres, tipos, nulabilidad y clave primaria reportados.
    """
    def type_sql(c: ColumnMeta) -> str:
        t = c.type_name
        if map_type(c.jdbc_type, c.type_name, c.size, c.scale).ds_type == "DECIMAL":
            # NUMERIC sin precisión (p. ej. PostgreSQL) se reporta con tamaño 0: sin paréntesis
            return f"{t}({c.size},{c.scale})" if 0 < c.size <= 1000 else t
        if c.jdbc_type in (1, 12, -15, -9, -2, -3) and 0 < c.size < 2**31 - 1:
            return f"{t}({c.size})"
        return t

    qualified = f'"{schema}"."{table}"' if schema else f'"{table}"'
    lines = [f'    "{c.name}" {type_sql(c)}{"" if c.nullable else " NOT NULL"}' for c in columns]
    pk = [c.name for c in sorted((c for c in columns if c.primary_key), key=lambda c: c.pk_seq)]
    if pk:
        lines.append("    PRIMARY KEY (" + ", ".join(f'"{n}"' for n in pk) + ")")
    return f"CREATE TABLE {qualified} (\n" + ",\n".join(lines) + "\n);"
