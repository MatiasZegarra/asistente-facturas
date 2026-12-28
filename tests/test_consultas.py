import time
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from asistente.dominio.busqueda import Filtros
from asistente.aplicacion.buscar import buscar, describir
from asistente.adaptadores.salida.lectores.xml import leer_xml
from tests.piezas import procesar
from ejemplos import generar as g


@pytest.fixture
def lleno(almacen, tmp_path):
    g.escribir(tmp_path / "f")
    for f in (tmp_path / "f").glob("*.pdf"):
        f.unlink()
    procesar(tmp_path / "f", almacen)
    almacen.poner_nombre_corto("20000000001", "Andina Redes")
    return almacen


NOV = dict(desde=date(2026, 11, 1), hasta=date(2026, 11, 30))


@pytest.mark.parametrize(
    "filtros, esperadas",
    [
        (Filtros(), 12),
        (Filtros(**NOV), 6),
        (Filtros(**NOV, moneda="USD"), 4),
        (Filtros(proveedor="20000000001"), 4),
        (Filtros(con_detraccion=False), 3),
        (Filtros(con_detraccion=True, moneda="PEN"), 4),
        (Filtros(total_minimo=Decimal("1003.00")), 8),
        (Filtros(total_maximo=Decimal("377.60")), 2),
        (Filtros(texto_concepto="REPARACION de aire"), 1),
        (Filtros(texto_concepto="100%"), 0),
        (Filtros(numero="F001-305"), 1),
        (Filtros(numero="f001-00000305"), 1),
        (Filtros(numero="305"), 1),
        (Filtros(numero="05"), 0),
        (Filtros(numero="'; DROP TABLE facturas; --"), 0),
    ],
)
def test_filtros(lleno, filtros, esperadas):
    assert len(buscar(lleno, filtros).facturas) == esperadas
    assert len(lleno.facturas()) == 12


def test_limites_de_fecha_incluidos(lleno):
    f = Filtros(desde=date(2026, 11, 5), hasta=date(2026, 11, 12))
    assert [x.numero for x in buscar(lleno, f).facturas] == ["F001-0305", "F001-0306", "F002-1187"]


def test_totales_separados_por_moneda(lleno):
    t = {x.moneda: x for x in buscar(lleno, Filtros(**NOV)).totales}
    assert (t["USD"].facturas, t["USD"].total, t["USD"].neto) == (4, Decimal("3451.50"), Decimal("3076.26"))
    assert (t["PEN"].facturas, t["PEN"].total) == (2, Decimal("4189.00"))


def test_grupos_por_proveedor_y_moneda(lleno):
    grupos = buscar(lleno, Filtros(agrupar_por_proveedor=True)).grupos
    papelera = [(x.moneda, x.facturas) for x in grupos if x.ruc == "20000000004"]
    assert papelera == [("USD", 1), ("PEN", 2)]
    assert sum(x.facturas for x in grupos) == 12


def test_describe_lo_que_entendio(lleno):
    d = dict(describir(lleno, Filtros(**NOV, moneda="USD", proveedor="20000000001")))
    assert d == {"Fechas": "Del 01/11/2026 al 30/11/2026", "Moneda": "Dólares", "Proveedor": "Andina Redes"}
    assert describir(lleno, Filtros()) == [("Filtros", "Ninguno: todas las facturas")]


def test_mil_facturas_en_menos_de_un_segundo(almacen):
    base = leer_xml(g.xml(g.VALIDAS[0]))
    with almacen.transaccion():
        for i in range(1000):
            almacen.guardar_factura(replace(base, numero=f"F001-{i + 1}", fecha=date(2026, 1, 1) + timedelta(days=i % 360)), f"{i}.xml")
    inicio = time.perf_counter()
    assert len(buscar(almacen, Filtros(texto_concepto="internet")).facturas) == 1000
    assert time.perf_counter() - inicio < 1
