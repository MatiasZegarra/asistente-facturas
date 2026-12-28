from datetime import date
from decimal import Decimal

import pytest

from asistente.dominio.busqueda import Filtros
from asistente.aplicacion.reglas import interpretar

HOY = date(2026, 12, 26)
PROVEEDORES = [
    {"ruc": "20000000001", "razon_legal": "ANDINA DE REDES Y SERVICIOS S.A.C.", "nombre_corto": "Andina Redes"},
    {"ruc": "20000000002", "razon_legal": "SERVICIOS DE LIMPIEZA DEL NORTE S.A.C.", "nombre_corto": None},
    {"ruc": "20000000005", "razon_legal": "INSTALACIONES LUZ CLARA & HIJOS S.A.C.", "nombre_corto": "Luz Clara"},
]
CONCEPTOS = ["Servicio de internet, noviembre 2026", "Limpieza de oficinas, octubre 2026", "Tóner para impresoras", "Reparación de aire acondicionado"]


def leer(texto, anteriores=None, hoy=HOY):
    return interpretar(texto, hoy, PROVEEDORES, CONCEPTOS, anteriores)


def mes(a, m, ultimo):
    return dict(desde=date(a, m, 1), hasta=date(a, m, ultimo))


NOV = mes(2026, 11, 30)


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("facturas de noviembre en dólares", dict(**NOV, moneda="USD")),
        ("Dame todas las facturas", {}),
        ("facturas en dólares y soles", {}),
        ("facturas de setiembre", mes(2026, 9, 30)),
        ("facturas de febrero de 2024", mes(2024, 2, 29)),
        ("facturas de octubre y noviembre", dict(desde=date(2026, 10, 1), hasta=date(2026, 11, 30))),
        ("de octubre a diciembre 2025 en soles", dict(desde=date(2025, 10, 1), hasta=date(2025, 12, 31), moneda="PEN")),
        ("de noviembre 2025 a enero 2026", dict(desde=date(2025, 11, 1), hasta=date(2026, 1, 31))),
        ("facturas de 2025", dict(desde=date(2025, 1, 1), hasta=date(2025, 12, 31))),
        ("facturas de este mes", mes(2026, 12, 31)),
        ("las del mes pasado", NOV),
        ("facturas de este año", dict(desde=date(2026, 1, 1), hasta=date(2026, 12, 31))),
        ("el último trimestre", dict(desde=date(2026, 7, 1), hasta=date(2026, 9, 30))),
        ("del 05/11/2026 al 12/11/2026", dict(desde=date(2026, 11, 5), hasta=date(2026, 11, 12))),
        ("del 5 al 12 de noviembre", dict(desde=date(2026, 11, 5), hasta=date(2026, 11, 12))),
        ("facturas del 5 de noviembre", dict(desde=date(2026, 11, 5), hasta=date(2026, 11, 5))),
        ("desde el 1/12/2026", dict(desde=date(2026, 12, 1))),
        ("facturas con detracción mayores a 1,000", dict(con_detraccion=True, total_minimo=Decimal(1000))),
        ("sin detracción y menores de S/ 500.50", dict(con_detraccion=False, total_maximo=Decimal("500.50"), moneda="PEN")),
        ("entre 1000 y 2,500 soles", dict(total_minimo=Decimal(1000), total_maximo=Decimal(2500), moneda="PEN")),
        ("más de 5 mil dólares", dict(total_minimo=Decimal(5000), moneda="USD")),
        ("la factura F001-0305", dict(numero="F001-0305")),
        ("busca la factura 305", dict(numero="305")),
        ("todas las de Andina Redes", dict(proveedor="20000000001")),
        ("facturas de andina en noviembre", dict(**NOV, proveedor="20000000001")),
        ("facturas del RUC 20000000005", dict(proveedor="20000000005")),
        ("total por proveedor en soles", dict(moneda="PEN", agrupar_por_proveedor=True)),
        ("facturas de limpieza", dict(texto_concepto="limpieza")),
        ("facturas de aire acondicionado", dict(texto_concepto="aire acondicionado")),
        ('facturas con concepto "tóner"', dict(texto_concepto="toner")),
        ("comprobantes emitidos desde octubre", dict(desde=date(2026, 10, 1))),
        ("facturas hasta noviembre", dict(hasta=date(2026, 11, 30))),
        ("desde octubre hasta noviembre", dict(desde=date(2026, 10, 1), hasta=date(2026, 11, 30))),
        ("segunda quincena de noviembre", dict(desde=date(2026, 11, 16), hasta=date(2026, 11, 30))),
        ("primer semestre de 2025", dict(desde=date(2025, 1, 1), hasta=date(2025, 6, 30))),
        ("facturas hasta el 15 de noviembre", dict(hasta=date(2026, 11, 15))),
        ("desde el 5 de noviembre", dict(desde=date(2026, 11, 5))),
        ("desde el 5 de noviembre hasta el 10 de diciembre", dict(desde=date(2026, 11, 5), hasta=date(2026, 12, 10))),
        ("facturas de no más de 300 soles", dict(total_maximo=Decimal(300), moneda="PEN")),
        ("que no superen los 500", dict(total_maximo=Decimal(500))),
        ("no menos de 300", dict(total_minimo=Decimal(300))),
        ("tercer trimestre", dict(desde=date(2026, 7, 1), hasta=date(2026, 9, 30))),
        ("facturas en moneda extranjera", dict(moneda="USD")),
        ("que superen los tres mil soles", dict(total_minimo=Decimal(3000), moneda="PEN")),
        ("menos de mil dólares", dict(total_maximo=Decimal(1000), moneda="USD")),
        ("¿Cuánto facturó Luz Clara este año?", dict(desde=date(2026, 1, 1), hasta=date(2026, 12, 31), proveedor="20000000005")),
    ],
)
def test_entiende(texto, esperado):
    r = leer(texto)
    assert r.filtros == Filtros(**esperado)
    assert r.sin_entender == "" and r.aviso is None


def test_mes_futuro_es_del_anio_anterior():
    assert leer("facturas de noviembre", hoy=date(2026, 3, 5)).filtros.desde == date(2025, 11, 1)


@pytest.mark.parametrize("texto, resto", [("facturas de noviembre de mantenimiento preventivo", "mantenimiento preventivo"), ("hola", "hola"), ("facturas de octubre y diciembre", "octubre y diciembre")])
def test_dice_lo_que_no_entendio(texto, resto):
    assert leer(texto).sin_entender == resto


def test_lo_entendido_se_conserva_aunque_falte_algo():
    assert leer("facturas de noviembre de mantenimiento preventivo").filtros == Filtros(**NOV)


@pytest.mark.parametrize("texto", ["facturas pendientes de pago", "facturas pagadas en noviembre", "qué facturas faltan pagar"])
def test_avisa_que_no_lleva_pagos(texto):
    r = leer(texto)
    assert "pago" in r.aviso and r.sin_entender == ""


@pytest.mark.parametrize(
    "texto, cambia",
    [
        ("solo en soles", dict(moneda="PEN")),
        ("y de octubre", mes(2026, 10, 31)),
        ("ahora en ambas monedas", dict(moneda=None)),
        ("solo las de Luz Clara", dict(proveedor="20000000005")),
        ("solo con detracción", dict(con_detraccion=True)),
    ],
)
def test_seguimiento_parte_de_lo_anterior(texto, cambia):
    antes = dict(**NOV, moneda="USD")
    r = leer(texto, Filtros(**antes))
    assert r.filtros == Filtros(**{**antes, **cambia}) and r.sin_entender == ""


def test_una_busqueda_nueva_no_hereda():
    assert leer("facturas en soles", Filtros(**NOV)).filtros == Filtros(moneda="PEN")


@pytest.mark.parametrize("texto", ["", "   ", "31/02/2026", "del 40 al 50 de noviembre", "((((", "$$$", "a" * 500, "entre 9 y"])
def test_nunca_falla(texto):
    leer(texto)


@pytest.mark.parametrize(
    "texto, esperado, corregida",
    [
        ("facturas de octuvre", mes(2026, 10, 31), "octubre"),
        ("facturas de novienbre", NOV, "noviembre"),
        ("facturas de setpiembre", mes(2026, 9, 30), None),
        ("facturas en dolraes", dict(moneda="USD"), "dolares"),
        ("facturas de limpiesa", dict(texto_concepto="limpieza"), "limpieza"),
        ("factuas de limpieza", dict(texto_concepto="limpieza"), "facturas"),
        ("las de andnia redes", dict(proveedor="20000000001"), "andina"),
    ],
)
def test_corrige_errores_de_tecleo(texto, esperado, corregida):
    r = leer(texto)
    assert r.filtros == Filtros(**esperado) and r.sin_entender == "" and len(r.correcciones) == 1
    assert corregida is None or list(r.correcciones.values()) == [corregida]


@pytest.mark.parametrize(
    "texto",
    ["facturas de jumio", "gastos de marketing", "la última semana", 'concepto "limpiesa"', "la factura F001-0305",
     "reparaciones", "comprobantes emitidos", "facturas de agua", "compras de mayo", "facturas de vigilancia"],
)
def test_no_corrige_lo_dudoso_ni_lo_correcto(texto):
    assert leer(texto).correcciones == {}
