from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ColumnMeta:
    """Columna tal como la reporta JDBC DatabaseMetaData.getColumns()."""
    name: str
    jdbc_type: int
    type_name: str
    size: int = 0
    scale: int = 0
    nullable: bool = True
    primary_key: bool = False
    pk_seq: int = 0
    ordinal: int = 0
    remarks: str = ""
    # Se rellena en jdbc.py; sirve para el DDL de vista previa
    default: str | None = None
    extra: dict = field(default_factory=dict)
