"""Copias de seguridad de la base de datos, en la carpeta de datos."""
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

CONSERVAR = 14


def copiar(carpeta_datos: Path, nombre: str) -> Path | None:
    """Crea la copia si hay base de datos y aún no existe una con ese nombre."""
    origen, destino = carpeta_datos / "facturas.db", carpeta_datos / "copias" / f"facturas-{nombre}.db"
    if not origen.exists() or destino.exists():
        return None
    destino.parent.mkdir(exist_ok=True)
    temporal = destino.with_suffix(".tmp")
    temporal.unlink(missing_ok=True)
    with closing(sqlite3.connect(origen)) as a, closing(sqlite3.connect(temporal)) as b:
        a.backup(b)
        if b.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("La base de datos está dañada.")
    temporal.replace(destino)  # solo aparece con su nombre si terminó bien
    for vieja in sorted(destino.parent.glob("facturas-????-??-??*.db"))[:-CONSERVAR]:
        vieja.unlink()
    return destino


def copia_diaria(carpeta_datos: Path, ahora: datetime | None = None) -> Path | None:
    return copiar(carpeta_datos, f"{ahora or datetime.now():%Y-%m-%d}")
