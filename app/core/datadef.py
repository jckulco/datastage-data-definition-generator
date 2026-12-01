"""Genera el JSON de un Data Definition de DataStage y el ZIP importable.

El formato replica el que produce `cpdctl dsjob export-tabledef`:

    data_definition/<NOMBRE>.json
    DataStage-README.json

y se importa con `cpdctl dsjob import-zip`.

Autor: Julio César García Hernández · https://www.linkedin.com/in/jcgarciahdz/
"""
from __future__ import annotations

import io
import json
import re
import zipfile

from .models import ColumnMeta
from .type_mapping import MappedType, map_type

# Propiedades por columna tal como las guarda la plataforma. Los valores
# (p. ej. ds_data_type, field_pos, key_position) se copiaron del export real:
# la plataforma los acepta así, aunque parezcan valores por defecto.
COLUMN_PROPERTIES_TEMPLATE: dict = {
    "APTFieldProperties": "",
    "Maps from input column": "",
    "MisFieldProperties": " ",
    "alphabet": "",
    "charset": "",
    "cycle": "",
    "data_element": "null",
    "default": "",
    "delim": "",
    "delim_string": "",
    "description": " ",
    "display_size": 0,
    "ds_data_type": "WSMQ.QUEUENAME",
    "ds_scd_purpose": 0,
    "ds_sync_indicator": 0,
    "export_ebcdic_as_ascii": False,
    "extended": "",
    "extended_precision": 0,
    "field_pos": 1,
    "generate": False,
    "key_position": 1,
    "link_keep": False,
    "max_width": 0,
    "occurs_varying": 0,
    "pad_char": "",
    "padchar": "",
    "position": 0,
    "prefix": 0,
    "primary_key": False,
    "quote": "",
    "sign_option": 0,
    "skip": "",
    "sqltype": 1,
    "tagcase": 0,
    "tagged_subrec": 0,
    "time_scale": 0,
    "width": 0,
}

DS_INFO: dict = {
    "field_defaults": {"delim": ",", "print_field": False, "quote": "double"},
    "record_level": {"final_delim": "end", "intact": {}},
    "type_defaults": {
        "date": {"julian": False},
        "decimal": {"packed_check": False, "packed_signed": False},
        "string": {"export_ebcdic_as_ascii": False, "import_ascii_as_ebcdic": False},
        "time": {"midnight_seconds": False},
    },
}

_INVALID_NAME_CHARS = re.compile(r"[^A-Za-z0-9_\-]+")


def sanitize_name(name: str) -> str:
    """Nombre de asset seguro: letras, números, guion y guion bajo."""
    cleaned = _INVALID_NAME_CHARS.sub("_", name.strip()).strip("_")
    if not cleaned:
        raise ValueError("El nombre del Data Definition no puede quedar vacío.")
    return cleaned


def mapped_type_of(col: ColumnMeta) -> MappedType:
    return map_type(col.jdbc_type, col.type_name, col.size, col.scale)


def build_column(col: ColumnMeta) -> dict:
    mapped = mapped_type_of(col)
    props = dict(COLUMN_PROPERTIES_TEMPLATE)
    props["primary_key"] = col.primary_key
    if col.remarks:
        props["description"] = col.remarks
    return {
        "name": col.name,
        "type": {
            "length": mapped.length,
            "nullable": col.nullable and not col.primary_key,
            "scale": mapped.scale,
            "signed": mapped.signed,
            "type": mapped.ds_type,
        },
        "properties": props,
    }


def build_data_definition(name: str, columns: list[ColumnMeta], description: str = "") -> dict:
    if not columns:
        raise ValueError("Selecciona al menos una columna.")
    return {
        "metadata": {
            "name": sanitize_name(name),
            "asset_type": "data_definition",
            "description": description,
        },
        "entity": {
            "column_info": {},
            "data_asset": {
                "additionalProperties": {},
                "columns": [build_column(c) for c in columns],
                "dataset": True,
                "mime_type": "application/json",
            },
            "data_definition": {},
            "ds_info": DS_INFO,
        },
    }


def _dumps(obj: dict) -> str:
    return json.dumps(obj, indent=4, ensure_ascii=False)


def build_zip(definitions: list[dict], project_id: str = "", project_name: str = "") -> bytes:
    """ZIP con el mismo layout que `export-tabledef`."""
    readme = {
        "project_name": project_name,
        "project_id": project_id,
        "created_by": "",
        "created_at": "",
        "environment": "cpd4d",
        "services_info": None,
        "assets": [{"name": d["metadata"]["name"], "type": "tabledef"} for d in definitions],
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for d in definitions:
            zf.writestr(f"data_definition/{d['metadata']['name']}.json", _dumps(d))
        zf.writestr("DataStage-README.json", _dumps(readme))
    return buf.getvalue()
