"""Fallos encontrados al revisar el lector de PDF y el procesamiento."""
from dataclasses import replace

import pytest

from asistente.adaptadores.salida.lectores import documentos
from asistente.adaptadores.salida.lectores.general import leer_general
from asistente.adaptadores.salida.lectores.pdf import tipo_ajeno
from tests.piezas import procesar
from asistente.adaptadores.salida.lectores.tabla import leer_conceptos
from ejemplos import generar as g
from tests.test_lector_general import BASE

PROVEEDOR = "ACME FICTICIA S.A.C.\nRUC 20000000001\nFACTURA ELECTRÓNICA\nF001-77"
FECHA = "Fecha de emisión: 05/11/2026"
CLIENTE = "Señores: CLIENTE S.A."


def leer(viejo, nuevo):
    assert viejo in BASE
    return leer_general(BASE.replace(viejo, nuevo))


# Fechas


def test_columnas_fec_vencimiento_y_fec_emision():
    assert str(leer(FECHA, "Fec. Vencimiento Fec. Emisión\n30/01/2026 01/01/2026").fecha) == "2026-01-01"


def test_no_usa_la_emision_de_la_guia():
    texto = "Fecha y hora de emisión: 05/11/2026\nGuía T001-1 Emisión: 04/11/2026"
    assert str(leer(FECHA, texto).fecha) == "2026-11-05"
    assert str(leer(FECHA, "Emisión: 05/11/2026\nGuía T001-1 Emisión: 04/11/2026").fecha) == "2026-11-05"


# Qué es factura y qué no


@pytest.mark.parametrize(
    "texto, ajeno",
    [
        ("NOTA DE CREDITO ELECTRONICA\nFC01-1\nDocumento que modifica: FACTURA ELECTRÓNICA F001-1", True),
        ("CONSTANCIA DE PAGO\nPago de factura electrónica F001-1", True),
        ("COMPROBANTE DE PAGO ELECTRONICO\nFACTURA F001-123", False),
        ("RECIBO DE SERVICIO\nFACTURA F001-123", False),
        ("FACTURA ELECTRÓNICA\nF001-1\nNota de crédito: no aplica", False),
    ],
)
def test_distingue_facturas_de_otros_documentos(texto, ajeno):
    assert (tipo_ajeno(texto) is not None) == ajeno


# A quién se emite y razón social


@pytest.mark.parametrize(
    "linea, esperado",
    [
        ("CLIENTE: INVERSIONES DOCUMENTALES SAC RUC: 20999999991", "INVERSIONES DOCUMENTALES SAC"),
        ("SEÑORES: GRUPO FORMAS SAC RUC: 20999999991", "GRUPO FORMAS SAC"),
        ("SEÑORES: GRUPO FORMA SAC FORMA DE PAGO: CONTADO", "GRUPO FORMA SAC"),
        ("CLIENTE: ACME SAC RUC 20999999991", "ACME SAC"),
        ("CLIENTE: ACME SAC DNI/RUC: 20999999991", "ACME SAC"),
        ("Señores:\nRUC 20999999991", ""),
        ("Nro. de cliente: 445566\nCliente: ACME SAC", "ACME SAC"),
        ("N° cliente: 445566\nCliente: ACME SAC", "ACME SAC"),
    ],
)
def test_nombre_de_a_quien_se_emite(linea, esperado):
    from asistente.adaptadores.salida.lectores.general import leer_receptor

    assert leer_receptor(BASE.replace(CLIENTE, linea)) == esperado


def test_el_proveedor_no_aparece_como_receptor():
    base = BASE.replace("ACME FICTICIA S.A.C.", "ACME FICTICIA SAC\nNombre/Razón Social: ACME FICTICIA S.A.C.")
    assert leer_general(base.replace(CLIENTE, "Señores CLIENTE S.A.")).receptor == ""


@pytest.mark.parametrize(
    "encabezado",
    [
        "FACTURA ELECTRÓNICA\nRUC 20000000001\nF001-77\nSAN ISIDRO\nBanco del Sur - Oficina",
        "SAN ISIDRO\nRUC 20000000001\nFACTURA ELECTRÓNICA\nF001-77",
    ],
)
def test_un_distrito_no_es_la_razon_social(encabezado):
    assert leer(PROVEEDOR, encabezado).razon_legal == "Proveedor con RUC 20000000001"


def test_el_cliente_en_el_primer_renglon_no_es_el_proveedor():
    from asistente.adaptadores.salida.lectores.general import _Lector

    texto = "CLIENTE:\nJUAN PEREZ LOPEZ\nFACTURA ELECTRONICA\nRUC 20000000001"
    assert _Lector(texto).razon_legal("20000000001") == "Proveedor con RUC 20000000001"


# Conceptos de la tabla

CABECERA = [(30, 100, "Cant."), (100, 100, "Descripción"), (400, 100, "Importe")]


def tabla(ruta, *paginas, hasta=700):
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(ruta), pagesize=(595, 842))
    for textos in paginas:
        for x in (25, 95, 390, 480):
            c.line(x, 842 - 90, x, 842 - hasta)
        for x, y, texto in textos:
            c.drawString(x, 842 - y, texto)
        c.showPage()
    c.save()
    return ruta.read_bytes()


def fila(y, texto, codigo="1.00"):
    return [(30, y, codigo), (100, y, texto), (400, y, "10.00")]


PIE = [(300, 300, "OP. GRAVADA"), (400, 300, "20.00"), (300, 320, "IGV 18%"), (400, 320, "3.60"), (300, 340, "TOTAL"), (400, 340, "23.60")]


def test_pagina_que_sigue_sin_cabecera_no_pierde_conceptos(tmp_path):
    datos = tabla(tmp_path / "a.pdf", CABECERA + fila(130, "Servicio uno"), fila(130, "Servicio dos") + PIE)
    assert leer_conceptos(datos) == ()  # incompleto: se usa el lector general


def test_totales_en_la_pagina_siguiente(tmp_path):
    datos = tabla(tmp_path / "a.pdf", CABECERA + fila(130, "Servicio uno"), PIE)
    assert leer_conceptos(datos) == ("Servicio uno",)


def test_pie_debajo_de_la_descripcion(tmp_path):
    pie = [(100, 300, "SON: TREINTA SOLES"), (100, 320, "IGV"), (400, 320, "3.60"), (100, 340, "TOTAL"), (400, 340, "23.60")]
    datos = tabla(tmp_path / "a.pdf", CABECERA + fila(130, "Servicio uno") + fila(150, "Servicio con IGV incluido") + pie)
    assert leer_conceptos(datos) == ("Servicio uno", "Servicio con IGV incluido")


@pytest.mark.parametrize("codigo", ["OP-1", "IGV-1", "TOTAL-1"])
def test_un_codigo_no_corta_la_tabla(tmp_path, codigo):
    filas = fila(130, "Servicio uno") + fila(150, "Servicio dos", codigo) + fila(170, "Servicio tres")
    assert leer_conceptos(tabla(tmp_path / "a.pdf", CABECERA + filas + PIE)) == ("Servicio uno", "Servicio dos", "Servicio tres")


def test_las_cuotas_no_son_conceptos(tmp_path):
    cuotas = [(30, 100, "Cant."), (100, 100, "Detalle de cuotas"), (400, 100, "Importe")] + fila(130, "Cuota 1 vence 30/12")
    assert leer_conceptos(tabla(tmp_path / "a.pdf", CABECERA + fila(130, "Servicio uno") + PIE, cuotas)) == ("Servicio uno",)


# Procesar


def version(monkeypatch, n):
    monkeypatch.setattr(documentos, "VERSION_LECTOR", n)


def poner(carpeta, nombre, f):
    (carpeta / nombre).write_bytes(g.xml(f))


def test_interrumpir_la_relectura_no_pierde_facturas(almacen, carpeta, monkeypatch):
    for i in range(4):
        g.pdf(g.VALIDAS[i], carpeta / f"{i}.pdf", "carta")
    procesar(carpeta, almacen)
    version(monkeypatch, 99)

    def cortar(i, n, nombre):
        if i == 2:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        procesar(carpeta, almacen, cortar)
    assert len(almacen.facturas()) == 4 and almacen.sin_leer() == []
    procesar(carpeta, almacen)
    assert len(almacen.facturas()) == 4 and almacen.archivos("revisar") == []


def test_al_releer_se_descarta_lo_que_ya_no_es_fiable(almacen, carpeta, monkeypatch):
    g.pdf(g.VALIDAS[0], carpeta / "a.pdf", "carta")
    procesar(carpeta, almacen)
    version(monkeypatch, 99)
    monkeypatch.setattr(documentos, "leer_texto", lambda datos: BASE.replace(FECHA, ""))
    procesar(carpeta, almacen)
    assert almacen.facturas() == [] and len(almacen.sin_leer()) == 1


def test_al_releer_puede_cambiar_el_numero(almacen, carpeta, monkeypatch):
    g.pdf(g.VALIDAS[0], carpeta / "a.pdf", "carta")
    procesar(carpeta, almacen)
    version(monkeypatch, 99)
    monkeypatch.setattr(documentos, "leer_texto", lambda datos: BASE)
    procesar(carpeta, almacen)
    assert [f.numero for f in almacen.facturas()] == ["F001-77"]


def test_un_fallo_pasajero_al_releer_conserva_la_factura(almacen, carpeta, monkeypatch):
    g.pdf(g.VALIDAS[0], carpeta / "a.pdf", "carta")
    procesar(carpeta, almacen)
    version(monkeypatch, 99)
    with monkeypatch.context() as m:
        m.setattr(documentos, "leer_texto", lambda datos: 1 / 0)
        procesar(carpeta, almacen)
    assert len(almacen.facturas()) == 1
    procesar(carpeta, almacen)
    assert len(almacen.facturas()) == 1 and almacen.archivos("revisar") == []


def test_xml_que_falla_una_vez_libera_su_pdf(almacen, carpeta, monkeypatch):
    poner(carpeta, "a.xml", g.VALIDAS[5])
    g.pdf(g.VALIDAS[5], carpeta / "a.pdf", "otro")
    with monkeypatch.context() as m:
        m.setattr(documentos, "leer_xml", lambda datos: 1 / 0)
        procesar(carpeta, almacen)
    procesar(carpeta, almacen)
    assert almacen.archivos("revisar") == [] and len(almacen.pdfs()) == 1


def test_una_version_nueva_separa_recibos_unidos_por_error(almacen, carpeta, monkeypatch):
    poner(carpeta, "a.xml", g.VALIDAS[3])
    g.pdf(g.VALIDAS[3], carpeta / "recibo.pdf", "recibo")
    with monkeypatch.context() as m:
        m.setattr(documentos, "leer_texto", lambda datos: f"{g.VALIDAS[3].ruc} {g.VALIDAS[3].numero} 1,003.00")
        procesar(carpeta, almacen)
    assert len(almacen.pdfs()) == 1
    version(monkeypatch, 99)
    procesar(carpeta, almacen)
    assert almacen.pdfs() == {} and almacen.archivos("revisar")[0].ajeno and len(almacen.facturas()) == 1


def test_completa_el_receptor_en_otra_pasada(almacen, carpeta):
    poner(carpeta, "a.xml", g.VALIDAS[0])
    procesar(carpeta, almacen)
    almacen.poner_receptor(almacen.facturas()[0].id, "")
    procesar(carpeta, almacen)
    assert almacen.facturas()[0].receptor == g.RECEPTOR[1]


def test_un_archivo_movido_actualiza_concepto_y_receptor(almacen, carpeta, monkeypatch):
    g.pdf(g.VALIDAS[0], carpeta / "a.pdf", "carta")
    with monkeypatch.context() as m:
        m.setattr(documentos, "leer_conceptos", lambda datos: ("mal",))
        procesar(carpeta, almacen)
    almacen.poner_receptor(almacen.facturas()[0].id, "")
    (carpeta / "sub").mkdir()
    (carpeta / "a.pdf").rename(carpeta / "sub" / "a.pdf")
    procesar(carpeta, almacen)
    f = almacen.facturas()[0]
    assert (f.archivo, f.concepto, f.receptor) == ("sub/a.pdf", g.VALIDAS[0].lineas[0][0], g.RECEPTOR[1])


def test_releer_corrige_un_nombre_mal_leido_del_pdf(almacen, carpeta, monkeypatch):
    g.pdf(g.VALIDAS[0], carpeta / "a.pdf", "carta")
    procesar(carpeta, almacen)
    almacen._db.execute("UPDATE proveedores SET razon_legal = 'SAN ISIDRO'")
    version(monkeypatch, 99)
    procesar(carpeta, almacen)
    assert almacen.facturas()[0].razon_legal == g.PROVEEDORES["redes"][1]
