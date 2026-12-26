from dataclasses import replace

import pytest

from asistente.lector_general import leer_general
from asistente.lector_pdf import leer_texto
from asistente.lector_xml import leer_xml
from asistente.modelo import DocumentoInvalido
from asistente.procesador import procesar
from ejemplos import generar as g

DISENOS = ["etiquetas", "columnas", "carta"]


def texto_de(tmp_path, f, diseno):
    g.pdf(f, tmp_path / "x.pdf", diseno)
    return leer_texto((tmp_path / "x.pdf").read_bytes())


@pytest.mark.parametrize("diseno", [*DISENOS, "ejemplo"])
@pytest.mark.parametrize("f", g.VALIDAS, ids=lambda f: f.numero)
def test_lee_lo_mismo_que_el_xml(tmp_path, f, diseno):
    pdf, xml = leer_general(texto_de(tmp_path, f, diseno)), leer_xml(g.xml(f))
    assert pdf.mismos_datos(xml), (pdf, xml)
    assert (pdf.razon_legal, pdf.conceptos, pdf.retencion) == (xml.razon_legal, xml.conceptos, False)


BASE = """ACME FICTICIA S.A.C.
RUC 20000000001
FACTURA ELECTRÓNICA
F001-77
Fecha de emisión: 05/11/2026
Señores: CLIENTE S.A.
RUC 20999999991
Moneda: SOLES
Descripción Importe
Servicio de prueba 100.00
Op. gravada S/ 100.00
IGV 18% S/ 18.00
Importe total S/ 118.00"""


@pytest.mark.parametrize(
    "viejo, nuevo, falta",
    [
        ("IGV 18% S/ 18.00", "IGV 18% S/ 19.00", "montos"),
        ("Fecha de emisión: 05/11/2026", "Fecha de vencimiento: 05/11/2026", "fecha"),
        ("Fecha de emisión: 05/11/2026", "Fecha de emisión: 35/11/2026", "fecha"),
        ("Moneda: SOLES", "Moneda: DÓLARES", "moneda"),
        ("RUC 20000000001\n", "", "RUC"),
        ("F001-77", "F001-77 F001-78", "número"),
        ("Importe total S/ 118.00", "Importe total S/ 118.00\nOperación sujeta a detracción", "detracción"),
        ("Importe total S/ 118.00", "Importe total S/ 118.00\nDetracción 12% o 10% de detracción", "detracción"),
    ],
)
def test_ante_la_duda_dice_que_falta(viejo, nuevo, falta):
    assert viejo in BASE
    with pytest.raises(DocumentoInvalido, match=falta):
        leer_general(BASE.replace(viejo, nuevo))


def test_base_y_variantes_validas():
    assert leer_general(BASE).total == 118
    assert leer_general(BASE + "\nPagos: BCP soles 1-2, BBVA dólares 3-4").moneda == "PEN"
    assert leer_general(BASE + "\nCuota 1 05/12/2026 118.00\nDetracción 12%: S/ 14.16").pct_detraccion == g.Decimal("0.12")
    assert leer_general(BASE + "\nRetención 3%: 3.54").retencion
    assert leer_general(BASE.replace("ACME FICTICIA S.A.C.", "Juana Inventada")).razon_legal == "Proveedor con RUC 20000000001"


def test_no_es_factura():
    with pytest.raises(DocumentoInvalido, match="no parece"):
        leer_general("Estado de cuenta\nTotal S/ 10.00")


@pytest.mark.parametrize("diseno", DISENOS)
def test_carpeta_solo_con_pdf(almacen, carpeta, diseno):
    for i, f in enumerate(g.VALIDAS):
        g.pdf(f, carpeta / f"{i}.pdf", diseno)
    r = procesar(carpeta, almacen)
    assert (r.nuevas, r.revisar) == (12, 0) and {f.origen for f in almacen.facturas()} == {"PDF"}
    antes = almacen.volcado()
    procesar(carpeta, almacen)
    assert almacen.volcado() == antes


def test_retencion_del_pdf_a_revision(almacen, carpeta, tmp_path, monkeypatch):
    from asistente import procesador

    monkeypatch.setattr(procesador, "leer_texto", lambda b: BASE + "\nRetención 3%: 3.54")
    (carpeta / "a.pdf").write_bytes(b"x")
    procesar(carpeta, almacen)
    assert almacen.facturas() == [] and "retención" in almacen.archivos("revisar")[0].motivo


def test_el_nombre_del_pdf_no_cambia_el_del_xml(almacen, carpeta):
    (carpeta / "a.xml").write_bytes(g.xml(g.VALIDAS[0]))
    procesar(carpeta, almacen)
    original = almacen.facturas()[0].razon_legal
    g.pdf(replace(g.VALIDAS[3]), carpeta / "b.pdf", "carta")
    procesar(carpeta, almacen)
    assert {f.razon_legal for f in almacen.facturas()} == {original}
