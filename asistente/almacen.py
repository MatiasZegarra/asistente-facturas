"""Guarda facturas, proveedores y archivos en SQLite. Los montos van en céntimos enteros."""
import sqlite3
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from .modelo import Factura, NoEsFactura

ESQUEMA = """
CREATE TABLE IF NOT EXISTS proveedores (
    ruc TEXT PRIMARY KEY, razon_legal TEXT NOT NULL, nombre_corto TEXT
);
CREATE TABLE IF NOT EXISTS facturas (
    id INTEGER PRIMARY KEY, ruc TEXT NOT NULL REFERENCES proveedores(ruc),
    numero TEXT NOT NULL, clave TEXT NOT NULL, fecha TEXT NOT NULL, moneda TEXT NOT NULL,
    importe INTEGER NOT NULL, igv INTEGER NOT NULL, total INTEGER NOT NULL,
    pct_detraccion TEXT NOT NULL, origen TEXT NOT NULL, archivo TEXT NOT NULL, receptor TEXT NOT NULL DEFAULT '',
    UNIQUE (ruc, clave)
);
CREATE INDEX IF NOT EXISTS facturas_fecha ON facturas(fecha);
CREATE TABLE IF NOT EXISTS lineas (
    factura_id INTEGER NOT NULL REFERENCES facturas(id) ON DELETE CASCADE,
    orden INTEGER NOT NULL, descripcion TEXT NOT NULL, PRIMARY KEY (factura_id, orden)
);
CREATE TABLE IF NOT EXISTS archivos (
    ruta TEXT PRIMARY KEY, huella TEXT NOT NULL, tipo TEXT NOT NULL,
    estado TEXT NOT NULL CHECK (estado IN ('leido', 'revisar')),
    motivo TEXT, factura_id INTEGER REFERENCES facturas(id) ON DELETE SET NULL
);
"""


def plano(texto: str) -> str:
    """Minúsculas y sin tildes, para comparar textos."""
    sin = unicodedata.normalize("NFD", texto.casefold())
    return "".join(c for c in sin if not unicodedata.combining(c))


def _centimos(valor: Decimal) -> int:
    return int(valor * 100)


@dataclass(frozen=True, kw_only=True)
class FacturaGuardada(Factura):
    id: int
    nombre_corto: str | None
    archivo: str

    @property
    def nombre(self) -> str:
        return self.nombre_corto or self.razon_legal


PENDIENTE = "Pendiente de volver a leer."


@dataclass(frozen=True)
class Archivo:
    """`motivo` explica por qué hay que revisarlo o, en un PDF leído, en qué no coincide con su XML."""

    ruta: str
    huella: str
    tipo: str
    estado: str
    motivo: str | None
    factura_id: int | None

    @property
    def por_releer(self) -> bool:
        """Su factura sigue siendo válida mientras se vuelve a leer con una versión nueva del lector."""
        return self.estado == "revisar" and self.factura_id is not None

    @property
    def ajeno(self) -> bool:
        """Es otro tipo de documento: está bien fuera y no hay que revisarlo."""
        return self.estado == "revisar" and self.factura_id is None and (self.motivo or "").startswith(NoEsFactura.PREFIJO)


class Almacen:
    def __init__(self, ruta: Path):
        self._db = sqlite3.connect(ruta, isolation_level=None, check_same_thread=False, timeout=10)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.create_function("plano", 1, plano, deterministic=True)
        self._db.executescript(ESQUEMA)
        if "receptor" not in {c["name"] for c in self._db.execute("PRAGMA table_info(facturas)")}:  # base de una versión anterior
            self._db.execute("ALTER TABLE facturas ADD COLUMN receptor TEXT NOT NULL DEFAULT ''")

    def cerrar(self) -> None:
        self._db.close()

    @contextmanager
    def transaccion(self):
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    @property
    def version_lector(self) -> int:
        """Con qué versión del lector de PDF se procesó la carpeta por última vez."""
        return self._db.execute("PRAGMA user_version").fetchone()[0]

    @version_lector.setter
    def version_lector(self, version: int) -> None:
        self._db.execute(f"PRAGMA user_version = {int(version)}")

    def facturas(self, donde: str = "1", valores: tuple = ()) -> list[FacturaGuardada]:
        """`donde` es SQL escrito en el código; los valores van siempre como parámetros."""
        filas = self._db.execute(
            f"SELECT f.*, p.razon_legal, p.nombre_corto FROM facturas f JOIN proveedores p USING (ruc) "
            f"WHERE {donde} ORDER BY f.fecha, f.ruc, f.clave",
            valores,
        ).fetchall()
        lineas: dict[int, list[str]] = {}
        for factura_id, descripcion in self._db.execute("SELECT factura_id, descripcion FROM lineas ORDER BY factura_id, orden"):
            lineas.setdefault(factura_id, []).append(descripcion)
        return [
            FacturaGuardada(
                id=r["id"], ruc=r["ruc"], razon_legal=r["razon_legal"], nombre_corto=r["nombre_corto"],
                numero=r["numero"], fecha=date.fromisoformat(r["fecha"]), moneda=r["moneda"],
                importe=Decimal(r["importe"]) / 100, igv=Decimal(r["igv"]) / 100, total=Decimal(r["total"]) / 100,
                pct_detraccion=Decimal(r["pct_detraccion"]), conceptos=tuple(lineas.get(r["id"], ())),
                origen=r["origen"], archivo=r["archivo"], receptor=r["receptor"],
            )
            for r in filas
        ]

    def buscar_clave(self, f: Factura) -> FacturaGuardada | None:
        return self.buscar_referencia(f.ruc, f.clave)

    def buscar_referencia(self, ruc: str, clave: str) -> FacturaGuardada | None:
        return next(iter(self.facturas("f.ruc = ? AND f.clave = ?", (ruc, clave))), None)

    def pdfs(self) -> dict[int, tuple[str, str | None]]:
        """PDF de cada factura y en qué no coincide con el XML. Si hay varios, primero el que no coincide."""
        filas = self._db.execute(
            "SELECT factura_id, ruta, motivo FROM archivos WHERE tipo = 'PDF' AND estado = 'leido' "
            "AND factura_id IS NOT NULL ORDER BY motivo IS NOT NULL, ruta DESC"
        )
        return {r["factura_id"]: (r["ruta"], r["motivo"]) for r in filas}

    def guardar_factura(self, f: Factura, archivo: str) -> int:
        self._db.execute(
            "INSERT INTO proveedores (ruc, razon_legal) VALUES (?, ?) "
            "ON CONFLICT (ruc) DO UPDATE SET razon_legal = excluded.razon_legal "
            "WHERE ? OR razon_legal = 'Proveedor con RUC ' || ruc",
            (f.ruc, f.razon_legal, f.origen == "XML"),  # el nombre leído de un PDF es menos fiable
        )
        cursor = self._db.execute(
            "INSERT INTO facturas (ruc, numero, clave, fecha, moneda, importe, igv, total, pct_detraccion, origen, archivo, receptor) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (f.ruc, f.numero, f.clave, f.fecha.isoformat(), f.moneda, _centimos(f.importe), _centimos(f.igv),
             _centimos(f.total), str(f.pct_detraccion), f.origen, archivo, f.receptor),
        )
        self._db.executemany(
            "INSERT INTO lineas VALUES (?, ?, ?)", [(cursor.lastrowid, i, c) for i, c in enumerate(f.conceptos)]
        )
        return cursor.lastrowid

    def reemplazar_factura(self, factura_id: int, f: Factura, archivo: str) -> int:
        """Cambia los datos de una factura por los de una nueva lectura."""
        if f.razon_legal != f"Proveedor con RUC {f.ruc}":  # sin XML, vale el nombre de la última lectura
            self._db.execute(
                "UPDATE proveedores SET razon_legal = ? WHERE ruc = ? AND NOT EXISTS "
                "(SELECT 1 FROM facturas WHERE facturas.ruc = proveedores.ruc AND origen = 'XML')", (f.razon_legal, f.ruc)
            )
        vinculados = [r[0] for r in self._db.execute("SELECT ruta FROM archivos WHERE factura_id = ?", (factura_id,))]
        self._db.execute("DELETE FROM facturas WHERE id = ?", (factura_id,))
        nueva = self.guardar_factura(f, archivo)
        self._db.executemany("UPDATE archivos SET factura_id = ? WHERE ruta = ?", [(nueva, ruta) for ruta in vinculados])
        return nueva

    def poner_receptor(self, factura_id: int, receptor: str) -> None:
        self._db.execute("UPDATE facturas SET receptor = ? WHERE id = ?", (receptor, factura_id))

    def cambiar_archivo_origen(self, factura_id: int, archivo: str) -> None:
        self._db.execute("UPDATE facturas SET archivo = ? WHERE id = ?", (archivo, factura_id))

    def archivos(self, estado: str | None = None) -> list[Archivo]:
        filas = self._db.execute("SELECT * FROM archivos WHERE ? IS NULL OR estado = ? ORDER BY ruta", (estado, estado))
        return [Archivo(**dict(r)) for r in filas]

    def sin_leer(self) -> list[Archivo]:
        """Facturas, o posibles facturas, que no se pudieron usar."""
        return [a for a in self.archivos("revisar") if not a.ajeno and not a.por_releer]

    def guardar_archivo(self, a: Archivo) -> None:
        self._db.execute(
            "INSERT INTO archivos (ruta, huella, tipo, estado, motivo, factura_id) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (ruta) DO UPDATE SET huella = excluded.huella, tipo = excluded.tipo, "
            "estado = excluded.estado, motivo = excluded.motivo, factura_id = excluded.factura_id",
            (a.ruta, a.huella, a.tipo, a.estado, a.motivo, a.factura_id),
        )

    def olvidar_archivo(self, ruta: str) -> None:
        self._db.execute("DELETE FROM archivos WHERE ruta = ?", (ruta,))

    def volver_a_leer(self, archivo: Archivo) -> None:
        """Conserva su factura, si la tiene, hasta terminar de leerlo."""
        self._db.execute("UPDATE archivos SET estado = 'revisar', motivo = ? WHERE ruta = ?", (PENDIENTE, archivo.ruta))

    def liberar_factura(self, factura_id: int) -> None:
        """Quita una factura cuyo archivo cambió; sus demás archivos se volverán a leer."""
        self._db.execute(
            "UPDATE archivos SET estado = 'revisar', motivo = ? WHERE factura_id = ?", (PENDIENTE, factura_id)
        )
        self._db.execute("DELETE FROM facturas WHERE id = ?", (factura_id,))

    def proveedores(self) -> list[dict]:
        filas = self._db.execute(
            "SELECT ruc, razon_legal, nombre_corto, COALESCE(nombre_corto, razon_legal) AS nombre FROM proveedores "
            "WHERE ruc IN (SELECT ruc FROM facturas) ORDER BY plano(nombre)"
        )
        return [dict(r) for r in filas]

    def conceptos(self) -> list[str]:
        return [r[0] for r in self._db.execute("SELECT DISTINCT descripcion FROM lineas")]

    def poner_nombre_corto(self, ruc: str, nombre: str) -> bool:
        limpio = " ".join(nombre.split()) or None
        return self._db.execute("UPDATE proveedores SET nombre_corto = ? WHERE ruc = ?", (limpio, ruc)).rowcount == 1

    def nombres_iniciales(self, nombres: dict[str, str]) -> int:
        """Agrega nombres cortos sin tocar los ya puestos. Sirve también para proveedores aún sin facturas."""
        with self.transaccion():
            return sum(
                self._db.execute(
                    "INSERT INTO proveedores (ruc, razon_legal, nombre_corto) VALUES (?, 'Proveedor con RUC ' || ?, ?) "
                    "ON CONFLICT (ruc) DO UPDATE SET nombre_corto = excluded.nombre_corto WHERE nombre_corto IS NULL",
                    (ruc, ruc, nombre),
                ).rowcount
                for ruc, nombre in nombres.items()
            )

    def volcado(self) -> str:
        """Todo el contenido como texto, para comparar en las pruebas."""
        return "\n".join(self._db.iterdump())
