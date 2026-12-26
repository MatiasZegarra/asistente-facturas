"""Busca facturas y suma sus totales, siempre separados por moneda."""
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .almacen import Almacen, FacturaGuardada, plano
from .modelo import MONEDAS, normalizar_numero


@dataclass(frozen=True)
class Filtros:
    desde: date | None = None
    hasta: date | None = None
    moneda: str | None = None
    proveedor: str | None = None  # RUC
    numero: str | None = None
    con_detraccion: bool | None = None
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


def buscar(almacen: Almacen, filtros: Filtros) -> Resultado:
    condiciones, valores = ["1"], []

    def agregar(sql: str, *v) -> None:
        condiciones.append(sql)
        valores.extend(v)

    if filtros.desde:
        agregar("f.fecha >= ?", filtros.desde.isoformat())
    if filtros.hasta:
        agregar("f.fecha <= ?", filtros.hasta.isoformat())
    if filtros.moneda:
        agregar("f.moneda = ?", filtros.moneda)
    if filtros.proveedor:
        agregar("f.ruc = ?", filtros.proveedor)
    if filtros.numero:
        clave = normalizar_numero(filtros.numero)
        if clave.isdigit():  # solo el correlativo, sin la serie
            agregar("substr(f.clave, instr(f.clave, '-') + 1) = ?", clave)
        else:
            agregar("f.clave = ?", clave)
    if filtros.con_detraccion is not None:
        agregar("(CAST(f.pct_detraccion AS REAL) > 0) = ?", int(filtros.con_detraccion))
    if filtros.total_minimo is not None:
        agregar("f.total >= ?", int(filtros.total_minimo * 100))
    if filtros.total_maximo is not None:
        agregar("f.total <= ?", int(filtros.total_maximo * 100))
    if filtros.texto_concepto:
        agregar(
            "EXISTS (SELECT 1 FROM lineas l WHERE l.factura_id = f.id AND instr(plano(l.descripcion), ?) > 0)",
            plano(filtros.texto_concepto),
        )
    facturas = almacen.facturas(" AND ".join(condiciones), tuple(valores))

    grupos: list[Total] = []
    if filtros.agrupar_por_proveedor:
        por_ruc: dict[str, list[FacturaGuardada]] = {}
        for f in facturas:
            por_ruc.setdefault(f.ruc, []).append(f)
        for propias in sorted(por_ruc.values(), key=lambda p: plano(p[0].nombre)):
            grupos += _sumar(propias, ruc=propias[0].ruc, nombre=propias[0].nombre)
    return Resultado(facturas, _sumar(facturas), grupos)


def describir(almacen: Almacen, filtros: Filtros) -> list[tuple[str, str]]:
    """Los filtros en palabras, para el Excel."""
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
        nombres = {p["ruc"]: p["nombre"] for p in almacen.proveedores()}
        salida.append(("Proveedor", nombres.get(filtros.proveedor, filtros.proveedor)))
    if filtros.numero:
        salida.append(("Número", filtros.numero))
    if filtros.con_detraccion is not None:
        salida.append(("Detracción", "Con detracción" if filtros.con_detraccion else "Sin detracción"))
    if filtros.total_minimo is not None:
        salida.append(("Total mínimo", f"{filtros.total_minimo:,.2f}"))
    if filtros.total_maximo is not None:
        salida.append(("Total máximo", f"{filtros.total_maximo:,.2f}"))
    if filtros.texto_concepto:
        salida.append(("Concepto contiene", filtros.texto_concepto))
    return salida or [("Filtros", "Ninguno: todas las facturas")]
