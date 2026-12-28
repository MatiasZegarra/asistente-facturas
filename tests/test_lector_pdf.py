from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from asistente.adaptadores.salida.lectores.pdf import leer_conocido as leer_pdf, leer_texto, referencias
from asistente.adaptadores.salida.lectores.xml import leer_xml
from asistente.dominio.factura import DocumentoInvalido
from tests.piezas import procesar
from ejemplos import generar as g

F = g.VALIDAS[4]  # F001-0306, US$ 320.00


def xml(carpeta, nombre, f=F):
    (carpeta / nombre).write_bytes(g.xml(f))


def motivos(almacen):
    return {a.ruta: a.motivo for a in almacen.archivos() if a.motivo}


def texto_de(tmp_path, f, diseno="ejemplo"):
    g.pdf(f, tmp_path / "x.pdf", diseno)
    return leer_texto((tmp_path / "x.pdf").read_bytes())


@pytest.mark.parametrize("f", [f for f in g.VALIDAS], ids=lambda f: f.numero)
def test_lee_lo_mismo_que_el_xml(tmp_path, f):
    pdf, original = leer_pdf(texto_de(tmp_path, f)), leer_xml(g.xml(f))
    assert pdf.mismos_datos(original) and pdf.origen == "PDF"
    assert (pdf.razon_legal, pdf.conceptos) == (original.razon_legal, original.conceptos)


def test_diseno_desconocido(tmp_path):
    texto = texto_de(tmp_path, F, "otro")
    assert leer_pdf(texto) is None and ("20000000001", "F001-306") in referencias(texto)


def test_danado_escaneado_y_nota(tmp_path):
    from reportlab.pdfgen import canvas

    with pytest.raises(DocumentoInvalido, match="dañado"):
        leer_texto(b"%PDF-1.4 roto")
    c = canvas.Canvas(str(tmp_path / "v.pdf"))
    c.rect(10, 10, 50, 50)
    c.save()
    with pytest.raises(DocumentoInvalido, match="escaneado"):
        leer_texto((tmp_path / "v.pdf").read_bytes())
    c = canvas.Canvas(str(tmp_path / "n.pdf"))
    c.drawString(50, 800, "NOTA DE CRÉDITO ELECTRÓNICA")
    c.drawString(50, 780, "RUC: 20000000001 modifica F001-0306")
    c.save()
    with pytest.raises(DocumentoInvalido, match="nota de crédito"):
        leer_texto((tmp_path / "n.pdf").read_bytes())


@pytest.mark.parametrize("diseno", ["ejemplo", "otro"])
def test_se_une_a_su_xml(almacen, carpeta, diseno):
    g.pdf(F, carpeta / "a.pdf", diseno)  # alfabéticamente antes que el XML
    xml(carpeta, "z.xml")
    r = procesar(carpeta, almacen)
    (f,) = almacen.facturas()
    assert f.origen == "XML" and almacen.pdfs() == {f.id: ("a.pdf", None)} and r.nuevas == 1 and not motivos(almacen)


@pytest.mark.parametrize("diseno", ["ejemplo", "otro"])
def test_diferencia_vale_el_xml_y_se_marca(almacen, carpeta, diseno):
    xml(carpeta, "a.xml")
    g.pdf(replace(F, lineas=(("Alquiler", "330.00"),)), carpeta / "a.pdf", diseno)
    procesar(carpeta, almacen)
    (f,) = almacen.facturas()
    assert f.importe == 320 and "total" in almacen.pdfs()[f.id][1]


def test_solo_pdf_se_usa(almacen, carpeta):
    g.pdf(F, carpeta / "a.pdf")
    procesar(carpeta, almacen)
    (f,) = almacen.facturas()
    assert (f.origen, f.total, f.fecha, f.pct_detraccion) == ("PDF", Decimal("377.60"), date(2026, 11, 5), Decimal("0.12"))


def test_desconocido_sin_xml_a_revision_hasta_que_llega(almacen, carpeta):
    g.pdf(F, carpeta / "a.pdf", "otro")
    procesar(carpeta, almacen)
    assert almacen.facturas() == [] and "no pude leer" in motivos(almacen)["a.pdf"]
    xml(carpeta, "b.xml")
    procesar(carpeta, almacen)
    assert len(almacen.pdfs()) == 1 and not motivos(almacen)


def test_el_xml_que_llega_despues_reemplaza_al_pdf(almacen, carpeta):
    g.pdf(replace(F, lineas=(("Alquiler", "330.00"),)), carpeta / "a.pdf")
    procesar(carpeta, almacen)
    almacen.poner_nombre_corto("20000000001", "Andina")
    xml(carpeta, "b.xml")
    r = procesar(carpeta, almacen)
    (f,) = almacen.facturas()
    assert (f.origen, f.importe, f.nombre, r.nuevas) == ("XML", 320, "Andina", 0) and "a.pdf" in motivos(almacen)


@pytest.mark.parametrize("malo", [g.CON_RETENCION, g.MONTO_NO_CUADRA], ids=["retencion", "no-cuadra"])
@pytest.mark.parametrize("antes", [True, False])
def test_el_pdf_no_reemplaza_a_un_xml_por_revisar(almacen, carpeta, malo, antes):
    g.pdf(replace(malo, retencion=False, total=None), carpeta / "otro-nombre.pdf")
    if antes:  # el PDF ya se había usado cuando llega el XML
        procesar(carpeta, almacen)
        assert len(almacen.facturas()) == 1
    xml(carpeta, "a.xml", malo)
    procesar(carpeta, almacen)
    assert almacen.facturas() == [] and "Su XML" in motivos(almacen)["otro-nombre.pdf"]


def test_xml_ilegible_con_el_mismo_nombre(almacen, carpeta):
    (carpeta / "a.xml").write_bytes(b"<roto")
    g.pdf(F, carpeta / "a.pdf")
    procesar(carpeta, almacen)
    assert almacen.facturas() == [] and "Su XML" in motivos(almacen)["a.pdf"]


def test_quitar_o_cambiar_el_pdf(almacen, carpeta):
    xml(carpeta, "a.xml")
    g.pdf(F, carpeta / "a.pdf")
    procesar(carpeta, almacen)
    g.pdf(replace(F, lineas=(("Alquiler", "330.00"),)), carpeta / "a.pdf")
    procesar(carpeta, almacen)
    assert "a.pdf" in motivos(almacen) and len(almacen.facturas()) == 1
    (carpeta / "a.pdf").unlink()
    r = procesar(carpeta, almacen)
    assert almacen.pdfs() == {} and r.ausentes == [] and len(almacen.facturas()) == 1


def test_xml_corregido_vuelve_a_comparar(almacen, carpeta):
    nueva = replace(F, lineas=(("Alquiler", "330.00"),))
    xml(carpeta, "a.xml")
    g.pdf(nueva, carpeta / "a.pdf")
    procesar(carpeta, almacen)
    xml(carpeta, "a.xml", nueva)
    procesar(carpeta, almacen)
    assert not motivos(almacen) and len(almacen.pdfs()) == 1


FACTURA_CON_DUDA = "Representación impresa de la factura electrónica"


@pytest.mark.parametrize(
    "texto, ajeno",
    [
        ("BANCO INVENTADO\nCONSTANCIA DE PAGO\nPago de la factura F001-77", True),
        ("Recibo de pago N° 12\nPago de la factura F001-77", True),
        ("Recibo de pago N° 12\nFactura F001-77", False),
        ("RECIBO POR HONORARIOS ELECTRÓNICO\nE001-5", True),
        ("BOLETA DE VENTA ELECTRÓNICA\nB001-5", True),
        ("NOTA DE CRÉDITO ELECTRÓNICA\nFC01-3", True),
        ("ACME S.A.C.\nRECIBO\n" + FACTURA_CON_DUDA, False),
        ("ACME S.A.C.\nFACTURA\nELECTRÓNICA\nConstancia de pago", False),
        ("ACME S.A.C.\nFACTURA ELECTRÓNICA\nRecibo: 123", False),
        ("Estado raro\nA pagar 10.00\nEmitido con su recibo de pago", False),
    ],
)
def test_solo_aparta_lo_que_claramente_no_es_factura(texto, ajeno):
    from asistente.adaptadores.salida.lectores.pdf import tipo_ajeno

    assert (tipo_ajeno(texto) is not None) == ajeno


def test_un_recibo_no_se_une_a_la_factura_que_menciona(almacen, carpeta):
    (carpeta / "a.xml").write_bytes(g.xml(g.VALIDAS[3]))
    g.pdf(g.VALIDAS[3], carpeta / "recibo.pdf", "recibo")
    procesar(carpeta, almacen)
    assert almacen.pdfs() == {}
    assert [(a.ruta, a.ajeno) for a in almacen.archivos("revisar")] == [("recibo.pdf", True)]
