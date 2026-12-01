import pytest

from app.core import type_mapping as tm


@pytest.mark.parametrize("jdbc,name,size,scale,expected", [
    (tm.BIGINT, "bigint", 19, 0, ("BIGINT", 0, 0, True)),
    (tm.INTEGER, "int4", 10, 0, ("INTEGER", 0, 0, True)),
    (tm.VARCHAR, "varchar", 150, 0, ("VARCHAR", 150, 0, False)),
    (tm.DATE, "date", 10, 0, ("DATE", 0, 0, False)),
    (tm.DECIMAL, "numeric", 14, 2, ("DECIMAL", 14, 2, False)),
    (tm.NUMERIC, "numeric", 5, 2, ("DECIMAL", 5, 2, False)),
    (tm.TIMESTAMP, "timestamp", 29, 6, ("TIMESTAMP", 0, 0, False)),
    (tm.MSSQL_DATETIMEOFFSET, "datetimeoffset", 34, 7, ("TIMESTAMP", 0, 0, False)),
    (tm.BIT, "bit", 1, 0, ("BIT", 0, 0, False)),
])
def test_basic_mapping(jdbc, name, size, scale, expected):
    m = tm.map_type(jdbc, name, size, scale)
    assert (m.ds_type, m.length, m.scale, m.signed) == expected


def test_unbounded_varchar_becomes_zero_length():
    # varchar sin límite en PostgreSQL / varchar(max) en SQL Server
    assert tm.map_type(tm.VARCHAR, "varchar", 2147483647, 0).length == 0
    assert tm.map_type(tm.VARCHAR, "varchar", 0, 0).length == 0


def test_numeric_without_precision_warns():
    m = tm.map_type(tm.NUMERIC, "numeric", 0, 0)
    assert m.ds_type == "DECIMAL" and m.length == 38 and m.warning


def test_scale_never_exceeds_precision():
    assert tm.map_type(tm.DECIMAL, "decimal", 5, 9).scale == 5


def test_lobs_map_to_long_types():
    assert tm.map_type(tm.CLOB, "text", 0, 0).ds_type == "LONGVARCHAR"
    assert tm.map_type(tm.BLOB, "bytea", 0, 0).ds_type == "LONGVARBINARY"


def test_unknown_type_falls_back_with_warning():
    m = tm.map_type(tm.OTHER, "geometry", 0, 0)
    assert m.ds_type == "VARCHAR" and m.warning and "geometry" in m.warning


def test_uuid_and_json_special_cases():
    assert tm.map_type(tm.OTHER, "uuid", 0, 0).ds_type == "CHAR"
    assert tm.map_type(tm.OTHER, "uniqueidentifier", 0, 0).length == 36
    assert tm.map_type(tm.OTHER, "jsonb", 0, 0).ds_type == "LONGVARCHAR"


def test_verified_flag():
    assert tm.map_type(tm.BIGINT, "x", 0, 0).verified
    assert tm.map_type(tm.CHAR, "x", 11, 0).verified   # confirmado en DataStage con SQL Server
    for jdbc in (tm.TIMESTAMP, tm.TIME, tm.BIT, tm.LONGVARCHAR, tm.SMALLINT, tm.TINYINT, tm.FLOAT, tm.DOUBLE, tm.BINARY):
        assert tm.map_type(jdbc, "x", 10, 0).verified   # probados a mano en DataStage
    for jdbc in (tm.REAL, tm.NCHAR, tm.NVARCHAR, tm.VARBINARY, tm.LONGVARBINARY, tm.LONGNVARCHAR):
        assert not tm.map_type(jdbc, "x", 10, 0).verified   # aún sin probar
