"""Mapeo de tipos JDBC (java.sql.Types) a tipos de columna de DataStage.

Tipos VERIFICADOS contra la plataforma: BIGINT, INTEGER, VARCHAR, DATE, DECIMAL
(contra un Data Definition real exportado, tests/fixtures/CREDITO_ejemplo.json) y
CHAR, TIMESTAMP, TIME, BIT, LONGVARCHAR, SMALLINT, TINYINT, FLOAT, DOUBLE, BINARY
(importados y comprobados a mano en DataStage). El resto sigue la lista de tipos SQL
que ofrece DataStage, pero no se ha comprobado: ver README, sección "Tipos de datos".

Autor: Julio César García Hernández · https://www.linkedin.com/in/jcgarciahdz/
"""
from __future__ import annotations

from dataclasses import dataclass

# java.sql.Types / microsoft.sql.Types
BIT = -7
TINYINT = -6
SMALLINT = 5
INTEGER = 4
BIGINT = -5
FLOAT = 6
REAL = 7
DOUBLE = 8
NUMERIC = 2
DECIMAL = 3
CHAR = 1
VARCHAR = 12
LONGVARCHAR = -1
DATE = 91
TIME = 92
TIMESTAMP = 93
BINARY = -2
VARBINARY = -3
LONGVARBINARY = -4
OTHER = 1111
BLOB = 2004
CLOB = 2005
BOOLEAN = 16
NCHAR = -15
NVARCHAR = -9
LONGNVARCHAR = -16
NCLOB = 2011
SQLXML = 2009
TIME_WITH_TIMEZONE = 2013
TIMESTAMP_WITH_TIMEZONE = 2014
MSSQL_DATETIMEOFFSET = -155

# Tipos verificados contra la plataforma
VERIFIED_DS_TYPES = frozenset({
    "BIGINT", "INTEGER", "VARCHAR", "DATE", "DECIMAL", "CHAR",
    "TIMESTAMP", "TIME", "BIT", "LONGVARCHAR", "SMALLINT", "TINYINT", "FLOAT", "DOUBLE", "BINARY",
})

MAX_DECIMAL_PRECISION = 38
UNBOUNDED = 2**31 - 1


@dataclass(frozen=True)
class MappedType:
    ds_type: str
    length: int
    scale: int
    signed: bool
    warning: str | None = None

    @property
    def verified(self) -> bool:
        return self.ds_type in VERIFIED_DS_TYPES


def _bounded(size: int) -> int:
    """0 significa 'sin límite' en DataStage."""
    return 0 if size <= 0 or size >= UNBOUNDED else size


_SIMPLE = {
    BIT: ("BIT", False),
    BOOLEAN: ("BIT", False),
    TINYINT: ("TINYINT", True),
    SMALLINT: ("SMALLINT", True),
    INTEGER: ("INTEGER", True),
    BIGINT: ("BIGINT", True),
    REAL: ("REAL", True),
    FLOAT: ("FLOAT", True),
    DOUBLE: ("DOUBLE", True),
    DATE: ("DATE", False),
    TIME: ("TIME", False),
    TIME_WITH_TIMEZONE: ("TIME", False),
    TIMESTAMP: ("TIMESTAMP", False),
    TIMESTAMP_WITH_TIMEZONE: ("TIMESTAMP", False),
    MSSQL_DATETIMEOFFSET: ("TIMESTAMP", False),
}

_TEXT_BOUNDED = {CHAR: "CHAR", VARCHAR: "VARCHAR", NCHAR: "NCHAR", NVARCHAR: "NVARCHAR"}
_TEXT_LONG = {LONGVARCHAR: "LONGVARCHAR", LONGNVARCHAR: "LONGNVARCHAR",
              CLOB: "LONGVARCHAR", NCLOB: "LONGNVARCHAR", SQLXML: "LONGNVARCHAR"}
_BINARY_BOUNDED = {BINARY: "BINARY", VARBINARY: "VARBINARY"}
_BINARY_LONG = {LONGVARBINARY: "LONGVARBINARY", BLOB: "LONGVARBINARY"}


def map_type(jdbc_type: int, type_name: str, size: int, scale: int) -> MappedType:
    """Devuelve el tipo DataStage equivalente a una columna JDBC."""
    if jdbc_type in _SIMPLE:
        ds_type, signed = _SIMPLE[jdbc_type]
        return MappedType(ds_type, 0, 0, signed)

    if jdbc_type in (DECIMAL, NUMERIC):
        warning = None
        precision = size
        if precision <= 0 or precision > MAX_DECIMAL_PRECISION:
            warning = (f"Precisión {size} fuera de rango; se usó {MAX_DECIMAL_PRECISION}. "
                       "Revisa la escala.")
            precision = MAX_DECIMAL_PRECISION
        return MappedType("DECIMAL", precision, max(0, min(scale, precision)), False, warning)

    if jdbc_type in _TEXT_BOUNDED:
        return MappedType(_TEXT_BOUNDED[jdbc_type], _bounded(size), 0, False)
    if jdbc_type in _TEXT_LONG:
        return MappedType(_TEXT_LONG[jdbc_type], 0, 0, False)
    if jdbc_type in _BINARY_BOUNDED:
        return MappedType(_BINARY_BOUNDED[jdbc_type], _bounded(size), 0, False)
    if jdbc_type in _BINARY_LONG:
        return MappedType(_BINARY_LONG[jdbc_type], 0, 0, False)

    # Tipos específicos del motor que JDBC reporta como OTHER u otro código propio.
    name = (type_name or "").lower()
    if name in ("uuid", "uniqueidentifier"):
        return MappedType("CHAR", 36, 0, False)
    if name in ("json", "jsonb", "xml"):
        return MappedType("LONGVARCHAR", 0, 0, False)
    return MappedType("VARCHAR", 0, 0, False,
                      f"Tipo '{type_name}' (JDBC {jdbc_type}) sin equivalente; se usó VARCHAR sin longitud.")
