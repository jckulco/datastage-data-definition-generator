"""Integración con PostgreSQL REAL (binarios de pgserver, por TCP) y el driver JDBC de producción.

Se omite si pgserver o el .jar del driver no están disponibles.
"""
import pytest

from app.core import datadef, jdbc
from tests.conftest import PG_JAR

pytestmark = pytest.mark.skipif(not PG_JAR.is_file(), reason=f"No existe el driver {PG_JAR}")


@pytest.fixture()
def session(pg_url):
    s = jdbc.connect([str(PG_JAR)], pg_url, user="postgres", password="")
    yield s
    jdbc.disconnect(s.id)


def test_driver_class_autodetected():
    assert jdbc.detect_driver_classes(PG_JAR)[0] == "org.postgresql.Driver"


def test_connect_reports_product(session):
    assert "PostgreSQL" in session.product


def test_wrong_password_gives_readable_error(pg_url):
    # trust auth acepta cualquier clave; probamos un usuario inexistente en una BD inexistente
    with pytest.raises(jdbc.JdbcError) as e:
        jdbc.connect([str(PG_JAR)], pg_url.replace("/postgres", "/no_existe"), user="postgres")
    assert "no_existe" in str(e.value)


def test_bad_jar_path():
    with pytest.raises(jdbc.JdbcError, match="No existe el driver"):
        jdbc.connect(["/no/existe.jar"], "jdbc:postgresql://x/y")


def test_url_not_accepted_by_driver(pg_url):
    with pytest.raises(jdbc.JdbcError, match="no acepta la URL"):
        jdbc.connect([str(PG_JAR)], "jdbc:mysql://x/y")


def test_list_schemas_and_tables(session):
    assert "ventas" in jdbc.list_schemas(session.id)
    tables = {t["name"]: t["type"] for t in jdbc.list_tables(session.id, "ventas")}
    assert tables["credito"] == "TABLE" and tables["v_credito"] == "VIEW"
    assert all(t["schema"] == "ventas" for t in jdbc.list_tables(session.id, "ventas"))


def test_columns_types_and_pk(session):
    cols = {c.name: c for c in jdbc.get_columns(session.id, "ventas", "credito")}
    assert cols["num_credito"].primary_key and not cols["num_credito"].nullable
    assert not cols["nombre"].nullable
    assert cols["nss"].size == 15 and cols["nss"].remarks == "Número de seguridad social"
    assert (cols["monto"].size, cols["monto"].scale) == (14, 2)
    m = {n: datadef.mapped_type_of(c) for n, c in cols.items()}
    assert (m["num_credito"].ds_type, m["producto_id"].ds_type, m["fecha"].ds_type) == ("BIGINT", "INTEGER", "DATE")
    assert (m["monto"].ds_type, m["monto"].length, m["monto"].scale) == ("DECIMAL", 14, 2)
    assert m["nombre"].ds_type == "VARCHAR" and m["nombre"].length == 0   # TEXT sin límite
    assert m["ts"].ds_type == "TIMESTAMP"
    assert m["token"].ds_type == "CHAR" and m["token"].length == 36
    assert m["datos"].ds_type == "LONGVARCHAR"
    assert m["libre"].warning  # NUMERIC sin precisión


def test_order_is_by_ordinal(session):
    names = [c.name for c in jdbc.get_columns(session.id, "ventas", "credito")]
    assert names[:3] == ["num_credito", "nss", "nombre"]


def test_composite_pk(session):
    cols = jdbc.get_columns(session.id, "ventas", "compuesta")
    pk = [c.name for c in sorted((c for c in cols if c.primary_key), key=lambda c: c.pk_seq)]
    assert pk == ["b", "a"]
    assert 'PRIMARY KEY ("b", "a")' in jdbc.render_ddl("ventas", "compuesta", cols)


def test_underscore_is_not_a_wildcard(session):
    # 'a_b_c' no debe devolver también las columnas de 'ab_c'
    cols = jdbc.get_columns(session.id, "ventas", "a_b_c")
    assert [c.name for c in cols] == ["y"]


def test_quoted_identifiers(session):
    cols = jdbc.get_columns(session.id, "ventas", "Tabla_Rara")
    assert cols[0].name == "Col A"


def test_missing_table(session):
    with pytest.raises(jdbc.JdbcError, match="No se encontraron columnas"):
        jdbc.get_columns(session.id, "ventas", "nada")


def test_ddl_rendering(session):
    cols = jdbc.get_columns(session.id, "ventas", "credito")
    ddl = jdbc.render_ddl("ventas", "credito", cols)
    assert ddl.startswith('CREATE TABLE "ventas"."credito" (')
    assert '"monto" numeric(14,2)' in ddl and '"nombre" text NOT NULL' in ddl
    # NUMERIC sin precisión: sin paréntesis (antes salía numeric(0,0))
    assert '"libre" numeric' in ddl and "numeric(0,0)" not in ddl and '"libre" numeric(' not in ddl


def test_end_to_end_zip_from_real_table(session):
    cols = jdbc.get_columns(session.id, "ventas", "credito")
    dd = datadef.build_data_definition("credito", cols)
    assert [c["name"] for c in dd["entity"]["data_asset"]["columns"]][0] == "num_credito"
    assert datadef.build_zip([dd])[:2] == b"PK"


def test_expired_session():
    with pytest.raises(jdbc.JdbcError, match="expiró"):
        jdbc.list_schemas("no-existe")
