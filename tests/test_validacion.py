from dataclasses import replace
from decimal import Decimal

import pytest

from asistente.adaptadores.salida.lectores.xml import leer_xml
from asistente.dominio.factura import normalizar_numero
from asistente.dominio.validacion import motivo_revision
from ejemplos import generar as g

BUENA = leer_xml(g.xml(g.VALIDAS[0]))


@pytest.mark.parametrize("f", g.VALIDAS, ids=lambda f: f.numero)
def test_las_validas_pasan(f):
    assert motivo_revision(leer_xml(g.xml(f))) is None


@pytest.mark.parametrize(
    "f, motivo", [(g.MONTO_NO_CUADRA, "no da el total"), (g.CON_RETENCION, "retención"), (g.OTRA_MONEDA, "EUR")]
)
def test_las_dudosas_van_a_revision(f, motivo):
    assert motivo in motivo_revision(leer_xml(g.xml(f)))


@pytest.mark.parametrize("dif, pasa", [("0.02", True), ("-0.02", True), ("0.03", False)])
def test_tolerancia_de_dos_centimos(dif, pasa):
    f = replace(BUENA, total=BUENA.total + Decimal(dif))
    assert (motivo_revision(f) is None) is pasa


@pytest.mark.parametrize(
    "cambio, motivo",
    [({"ruc": "123"}, "RUC"), ({"total": Decimal("1003.001")}, "decimales"), ({"pct_detraccion": Decimal("1.5")}, "porcentaje"), ({"importe": Decimal("-1"), "igv": Decimal(0), "total": Decimal("-1")}, "negativo")],
)
def test_datos_imposibles(cambio, motivo):
    assert motivo in motivo_revision(replace(BUENA, **cambio))


@pytest.mark.parametrize("a, b", [("F001-00000305", "F001-305"), ("f001 - 0305", "F001-305"), ("E001-45", "E001-45")])
def test_normaliza_el_numero(a, b):
    assert normalizar_numero(a) == b
