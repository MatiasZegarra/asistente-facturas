"""Qué se puede buscar y cómo se resume: siempre con los totales separados por moneda."""
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .documento import FacturaGuardada
from .factura import MONEDAS
from .texto import plano

# Datos de una factura que se pueden elegir para el Excel, en el orden del formato completo.
COLUMNAS = (
    "numero", "fecha", "nombre", "ruc", "concepto", "moneda", "importe", "igv", "total", "detraccion", "retencion", "neto",
    "estatus", "fecha_pago", "comentarios", "receptor",
)


@dataclass(frozen=True)
class Filtros:
    desde: date | None = None
    hasta: date | None = None
    moneda: str | None = None
    proveedor: str | None = None  # RUC
    numero: str | None = None
    con_detraccion: bool | None = None
    cancelada: bool | None = None  # pagada
    total_minimo: Decimal | None = None
    total_maximo: Decimal | None = None
    texto_concepto: str | None = None
    agrupar_por_proveedor: bool = False


@dataclass(frozen=True)
class Total:
    moneda: str
    facturas: int
    total: Decimal
    neto: Decimal
    ruc: str | None = None
    nombre: str | None = None


@dataclass(frozen=True)
class Resultado:
    facturas: list[FacturaGuardada]
    totales: list[Total]
    grupos: list[Total]


def _sumar(facturas: Iterable[FacturaGuardada], **datos) -> list[Total]:
    salida = []
    for moneda in MONEDAS:
        propias = [f for f in facturas if f.moneda == moneda]
        if propias:
            salida.append(Total(moneda, len(propias), sum(f.total for f in propias), sum(f.neto for f in propias), **datos))
    return salida


def resumir(facturas: list[FacturaGuardada], filtros: Filtros) -> Resultado:
    grupos: list[Total] = []
    if filtros.agrupar_por_proveedor:
        por_ruc: dict[str, list[FacturaGuardada]] = {}
        for f in facturas:
            por_ruc.setdefault(f.ruc, []).append(f)
        for propias in sorted(por_ruc.values(), key=lambda p: plano(p[0].nombre)):
            grupos += _sumar(propias, ruc=propias[0].ruc, nombre=propias[0].nombre)
    return Resultado(facturas, _sumar(facturas), grupos)


def describir(filtros: Filtros, nombres: dict[str, str]) -> list[tuple[str, str]]:
    """Los filtros en palabras, para el Excel. `nombres` es el de cada RUC."""
    dia = lambda d: d.strftime("%d/%m/%Y")
    salida = []
    if filtros.desde and filtros.hasta:
        salida.append(("Fechas", f"Del {dia(filtros.desde)} al {dia(filtros.hasta)}"))
    elif filtros.desde:
        salida.append(("Fechas", f"Desde el {dia(filtros.desde)}"))
    elif filtros.hasta:
        salida.append(("Fechas", f"Hasta el {dia(filtros.hasta)}"))
    if filtros.moneda:
        salida.append(("Moneda", MONEDAS[filtros.moneda]))
    if filtros.proveedor:
        salida.append(("Proveedor", nombres.get(filtros.proveedor, filtros.proveedor)))
    if filtros.numero:
        salida.append(("Número", filtros.numero))
    if filtros.con_detraccion is not None:
        salida.append(("Detracción", "Con detracción" if filtros.con_detraccion else "Sin detracción"))
    if filtros.cancelada is not None:
        salida.append(("Estatus", "Cancelado" if filtros.cancelada else "Sin cancelar"))
    if filtros.total_minimo is not None:
        salida.append(("Total mínimo", f"{filtros.total_minimo:,.2f}"))
    if filtros.total_maximo is not None:
        salida.append(("Total máximo", f"{filtros.total_maximo:,.2f}"))
    if filtros.texto_concepto:
        salida.append(("Concepto contiene", filtros.texto_concepto))
    return salida or [("Filtros", "Ninguno: todas las facturas")]
