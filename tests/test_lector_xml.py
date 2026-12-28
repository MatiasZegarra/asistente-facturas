from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from asistente.adaptadores.salida.lectores.xml import leer_xml
from asistente.dominio.factura import DocumentoInvalido
from ejemplos import generar as g


@pytest.mark.parametrize("f", g.VALIDAS, ids=lambda f: f.numero)
def test_lee_cada_factura_valida(f):
    r = leer_xml(g.xml(f))
    assert (r.ruc, r.razon_legal) == g.PROVEEDORES[f.proveedor]
    assert (r.numero, r.fecha, r.moneda) == (f.numero, date.fromisoformat(f.fecha), f.moneda)
    assert (r.importe, r.igv, r.total) == (f.importe, f.monto_igv, f.monto_total)
    assert r.pct_detraccion == (Decimal("0.12") if f.pct_detraccion else 0)
    assert r.conceptos == tuple(d for d, _ in f.lineas)
    assert r.origen == "XML" and not r.retencion


def test_porcentaje_en_ambos_formatos():
    a = leer_xml(g.xml(replace(g.VALIDAS[0], pct_detraccion="0.12")))
    b = leer_xml(g.xml(replace(g.VALIDAS[0], pct_detraccion="12.00")))
    assert a.pct_detraccion == b.pct_detraccion == Decimal("0.12")


def test_detecta_retencion():
    assert leer_xml(g.xml(g.CON_RETENCION)).retencion


def test_concepto_une_las_lineas():
    assert leer_xml(g.xml(g.VALIDAS[2])).concepto == "Papel bond. Archivadores"


def test_neto_usa_el_porcentaje_y_no_los_soles():
    r = leer_xml(g.xml(g.VALIDAS[0]))
    assert r.detraccion == Decimal("120.36") and r.neto == Decimal("882.64")


@pytest.mark.parametrize(
    "contenido, motivo",
    [
        (g.xml(g.VALIDAS[0])[:400], "dañado"),
        (b"", "dañado"),
        (g.xml(g.NOTA_CREDITO), "No es una factura: nota de crédito"),
        (g.xml(g.VALIDAS[0]).replace(b"<cbc:InvoiceTypeCode>01", b"<cbc:InvoiceTypeCode>03"), "No es una factura: boleta"),
        (g.xml(g.VALIDAS[0]).replace(b"2026-10-06", b"ayer"), "fecha"),
        (g.xml(g.VALIDAS[0]).replace(b">850.00</cbc:LineExtensionAmount><cbc:Pay", b">x</cbc:LineExtensionAmount><cbc:Pay"), "importe"),
        (g.xml(g.VALIDAS[0]).replace(b"<cbc:ID>F001-0298</cbc:ID>", b""), "número"),
        (g.xml(g.VALIDAS[0]).replace(b"<cbc:PaymentPercent>0.12</cbc:PaymentPercent>", b""), "detracción"),
    ],
)
def test_rechaza_con_motivo(contenido, motivo):
    with pytest.raises(DocumentoInvalido, match=motivo):
        leer_xml(contenido)


def test_no_resuelve_entidades_externas(tmp_path):
    secreto = tmp_path / "secreto.txt"
    secreto.write_text("SECRETO")
    dtd = f'<!DOCTYPE Invoice [<!ENTITY x SYSTEM "{secreto.as_uri()}">]>'.encode()
    malo = g.xml(g.VALIDAS[0]).replace(b"<Invoice ", dtd + b"<Invoice ", 1).replace(b"Servicio de internet", b"&x;")
    with pytest.raises(DocumentoInvalido, match="DTD"):
        leer_xml(malo)


def test_a_quien_se_emite():
    assert leer_xml(g.xml(g.VALIDAS[0])).receptor == g.RECEPTOR[1]
