"""El generador debe reproducir EXACTAMENTE el Data Definition que exportó watsonx."""
import json
import zipfile
from io import BytesIO
from pathlib import Path

import pytest

from app.core import datadef
from app.core.models import ColumnMeta
from app.core.type_mapping import BIGINT, DATE, DECIMAL, INTEGER, VARCHAR

FIXTURES = Path(__file__).parent / "fixtures"


def _columns_from_reference() -> list[ColumnMeta]:
    """Reconstruye las columnas JDBC equivalentes a las del export real."""
    ref = json.loads((FIXTURES / "CREDITO_ejemplo.json").read_text())
    cols = []
    for i, c in enumerate(ref["entity"]["data_asset"]["columns"], 1):
        t = c["type"]
        jdbc = {"BIGINT": BIGINT, "INTEGER": INTEGER, "VARCHAR": VARCHAR, "DATE": DATE, "DECIMAL": DECIMAL}[t["type"]]
        cols.append(ColumnMeta(
            name=c["name"], jdbc_type=jdbc, type_name=t["type"], size=t["length"], scale=t["scale"],
            nullable=t["nullable"], primary_key=c["properties"]["primary_key"], ordinal=i,
            remarks=""))
    return cols


def test_generated_json_equals_real_watsonx_export():
    ref = json.loads((FIXTURES / "CREDITO_ejemplo.json").read_text())
    generated = datadef.build_data_definition("CREDITO_ejemplo", _columns_from_reference())
    assert generated == ref


def test_zip_layout_matches_export_tabledef():
    dd = datadef.build_data_definition("CREDITO_ejemplo", _columns_from_reference())
    raw = datadef.build_zip([dd], project_id="p1")
    with zipfile.ZipFile(BytesIO(raw)) as zf:
        assert sorted(zf.namelist()) == ["DataStage-README.json", "data_definition/CREDITO_ejemplo.json"]
        readme = json.loads(zf.read("DataStage-README.json"))
        ref_readme = json.loads((FIXTURES / "DataStage-README.json").read_text())
        assert readme["assets"] == ref_readme["assets"]
        assert set(readme) == set(ref_readme)
        assert json.loads(zf.read("data_definition/CREDITO_ejemplo.json")) == dd


def test_primary_key_is_never_nullable():
    col = ColumnMeta("ID", BIGINT, "bigint", nullable=True, primary_key=True)
    assert datadef.build_column(col)["type"]["nullable"] is False


def test_remarks_become_description():
    col = ColumnMeta("X", VARCHAR, "varchar", size=10, remarks="Comentario")
    assert datadef.build_column(col)["properties"]["description"] == "Comentario"


def test_empty_columns_rejected():
    with pytest.raises(ValueError):
        datadef.build_data_definition("T", [])


@pytest.mark.parametrize("raw,expected", [("mi tabla", "mi_tabla"), ("a/b\\c", "a_b_c"), (" ok-1 ", "ok-1")])
def test_sanitize_name(raw, expected):
    assert datadef.sanitize_name(raw) == expected


def test_sanitize_name_rejects_empty():
    with pytest.raises(ValueError):
        datadef.sanitize_name("  ///  ")
