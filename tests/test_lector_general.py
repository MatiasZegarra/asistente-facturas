from dataclasses import replace

import pytest

from asistente.adaptadores.salida.lectores.general import leer_general
from asistente.adaptadores.salida.lectores.pdf import leer_texto
from asistente.adaptadores.salida.lectores.xml import leer_xml
from asistente.dominio.factura import DocumentoInvalido
from tests.piezas import procesar
from ejemplos import generar as g

DISENOS = ["etiquetas", "columnas", "carta"]
CON_TABLA = ["apilada", "sin_titulo", "centrada"]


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
    from asistente.adaptadores.salida.lectores import documentos

    monkeypatch.setattr(documentos, "leer_texto", lambda b: BASE + "\nRetención 3%: 3.54")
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


@pytest.mark.parametrize("diseno", CON_TABLA)
def test_carpeta_con_tablas_lee_datos_y_conceptos(almacen, carpeta, diseno):
    for i, f in enumerate(g.VALIDAS):
        g.pdf(f, carpeta / f"{i}.pdf", diseno)
    procesar(carpeta, almacen)
    assert [a.motivo for a in almacen.archivos("revisar")] == []
    esperadas = {x.clave: x for x in (leer_xml(g.xml(f)) for f in g.VALIDAS)}
    for f in almacen.facturas():
        assert f.mismos_datos(esperadas[f.clave])
        assert (f.razon_legal, f.conceptos) == (esperadas[f.clave].razon_legal, esperadas[f.clave].conceptos)


@pytest.mark.parametrize(
    "fecha",
    [
        "Emisión: 05/11/2026",
        "Fec. Emisión: 05/11/2026",
        "Fecha Entrega Fecha de Emisión\nN° Interno\nP 001 C 002\n01/01/2026 Crédito 05/11/2026",
        "Fecha de emisión\n05/11/2026 Vencimiento: 30/12/2026",
        "Fecha de emisión:\n05/11/2026 Fecha de vencimiento: 30/12/2026",
        "Fecha de emisión: 05/11/2026\nGuía T001-1 Emisión: 04/11/2026",
    ],
)
def test_formas_de_la_fecha(fecha):
    assert str(leer_general(BASE.replace("Fecha de emisión: 05/11/2026", fecha)).fecha) == "2026-11-05"


@pytest.mark.parametrize(
    "fecha",
    [
        "Fecha de emisión:\nFecha de vencimiento: 30/12/2026",
        "Fecha de emisión:\nLima\nVencimiento: 30/12/2026",
        "Fecha Entrega Fecha de Emisión\nN° Interno\nCrédito 30/12/2026",
        "Lugar de emisión: Lima\n30/12/2026",
    ],
)
def test_no_toma_otra_fecha_como_emision(fecha):
    with pytest.raises(DocumentoInvalido, match="fecha"):
        leer_general(BASE.replace("Fecha de emisión: 05/11/2026", fecha))


@pytest.mark.parametrize("texto", ["% Detracción: 12.00 Monto Detracción: 14.16", "12% Detracción 14.16"])
def test_porcentaje_delante_o_detras(texto):
    assert leer_general(f"{BASE}\n{texto}").pct_detraccion == g.Decimal("0.12")


def test_relee_los_pdf_guardados_con_un_lector_anterior(almacen, carpeta, monkeypatch):
    from asistente.adaptadores.salida.lectores import documentos

    g.pdf(g.VALIDAS[0], carpeta / "a.pdf", "centrada")
    g.pdf(g.VALIDAS[1], carpeta / "borrado.pdf", "centrada")
    with monkeypatch.context() as antes:
        antes.setattr(documentos, "VERSION_LECTOR", 0)
        antes.setattr(documentos, "leer_conceptos", lambda datos: ("mal",))
        procesar(carpeta, almacen)
    almacen.poner_nombre_corto(g.VALIDAS[0].ruc, "Andina")
    (carpeta / "borrado.pdf").unlink()
    procesar(carpeta, almacen)
    por_archivo = {f.archivo: f for f in almacen.facturas()}
    assert por_archivo["a.pdf"].concepto == g.VALIDAS[0].lineas[0][0] and por_archivo["a.pdf"].nombre == "Andina"
    assert por_archivo["borrado.pdf"].concepto == "mal"  # ya no se puede releer: se conserva


@pytest.mark.parametrize("diseno", [*DISENOS, *CON_TABLA, "ejemplo"])
def test_lee_a_quien_se_emite(tmp_path, diseno):
    from asistente.adaptadores.salida.lectores.pdf import leer_conocido

    texto = texto_de(tmp_path, g.VALIDAS[0], diseno)
    assert (leer_conocido(texto) or leer_general(texto)).receptor == g.RECEPTOR[1]


@pytest.mark.parametrize(
    "linea, esperado",
    [
        ("Servicio al cliente: 0-800-1234\nCLIENTE : FONDO INVENTADO I CÓDIGO CLIENTE : 123", "FONDO INVENTADO I"),
        ("Señores:\nFONDO INVENTADO I", "FONDO INVENTADO I"),
        ("Señores:\nDirección: Calle 1", ""),
        ("Nombre/Razón Social: FONDO INVENTADO I Dirección: Calle 1", "FONDO INVENTADO I"),
        ("Nombre/Razón Social: ACME FICTICIA S.A.C.", ""),  # es el propio proveedor
    ],
)
def test_formas_de_indicar_a_quien_se_emite(linea, esperado):
    assert leer_general(BASE.replace("Señores: CLIENTE S.A.", linea)).receptor == esperado


@pytest.mark.parametrize(
    "encabezado, esperado",
    [
        ("Canales de pago\nCondiciones de pago\nRUC 20000000001\nFACTURA ELECTRÓNICA\nBANCO INVENTADO\nF001-77", "BANCO INVENTADO"),
        ("RUC 20000000001\nFACTURA ELECTRÓNICA\nBANCO INVENTADO PERÚ\nF001-77", "BANCO INVENTADO PERÚ"),
        ("LIMA PERÚ\nRUC 20000000001\nFACTURA ELECTRÓNICA\nF001-77", "Proveedor con RUC 20000000001"),
        ("LIMA - LIMA\nAGENTE DE RETENCION\nRUC 20000000001\nFACTURA ELECTRÓNICA\nF001-77", "Proveedor con RUC 20000000001"),
        ("BANCO INVENTADO\nOTRO NOMBRE\nRUC 20000000001\nFACTURA ELECTRÓNICA\nF001-77", "Proveedor con RUC 20000000001"),
    ],
)
def test_nombre_sin_tipo_de_sociedad(encabezado, esperado):
    base = BASE.replace("ACME FICTICIA S.A.C.\nRUC 20000000001\nFACTURA ELECTRÓNICA\nF001-77", encabezado)
    assert leer_general(base).razon_legal == esperado


def test_completa_a_quien_se_emite_en_lo_ya_guardado(almacen, carpeta, monkeypatch):
    from asistente.adaptadores.salida.lectores import documentos

    (carpeta / "a.xml").write_bytes(g.xml(g.VALIDAS[0]))
    g.pdf(g.VALIDAS[1], carpeta / "b.pdf", "carta")
    with monkeypatch.context() as antes:
        antes.setattr(documentos, "VERSION_LECTOR", 1)
        procesar(carpeta, almacen)
    almacen._db.execute("UPDATE facturas SET receptor = ''")
    procesar(carpeta, almacen)
    assert [f.receptor for f in almacen.facturas()] == [g.RECEPTOR[1]] * 2


def test_abre_una_base_anterior_sin_la_columna(tmp_path):
    from asistente.adaptadores.salida.sqlite.repositorio import RepositorioSQLite

    a = RepositorioSQLite(tmp_path / "vieja.db")
    a.guardar_factura(leer_xml(g.xml(g.VALIDAS[0])), "a.xml")
    a._db.execute("ALTER TABLE facturas DROP COLUMN receptor")
    a.cerrar()
    a = RepositorioSQLite(tmp_path / "vieja.db")
    assert [f.receptor for f in a.facturas()] == [""]
    a.cerrar()
