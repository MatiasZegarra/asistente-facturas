import io
import re
from dataclasses import replace
from decimal import Decimal

import openpyxl
import pytest

from asistente.dominio.busqueda import Filtros
from asistente.aplicacion.buscar import buscar
from asistente.exportador import CABECERAS, crear_excel
from asistente.adaptadores.salida.lectores.xml import leer_xml
from tests.piezas import procesar
from ejemplos import generar as g


@pytest.fixture
def lleno(almacen, carpeta):
    for i, f in enumerate(g.VALIDAS):
        (carpeta / f"{i}.xml").write_bytes(g.xml(f))
    procesar(carpeta, almacen)
    return almacen


def abrir(almacen, filtros=Filtros(), valores=False):
    datos = crear_excel(almacen, buscar(almacen, filtros), filtros, "mi pregunta")
    return openpyxl.load_workbook(io.BytesIO(datos), data_only=valores)


def calcular(hoja, celda):
    """Evalúa las fórmulas sencillas del Excel (+, -, *, %) con decimales exactos."""
    v = hoja[celda].value
    if not (isinstance(v, str) and v.startswith("=")):
        return Decimal(str(v or 0))
    expresion = re.sub(r"([\d.]+)%", r"(D('\1')/100)", v[1:])
    return eval(re.sub(r"\b([A-Z]\d+)\b", r"C('\1')", expresion), {"D": Decimal, "C": lambda c: calcular(hoja, c)})


def test_columnas_en_orden(lleno):
    hoja = abrir(lleno)["Facturas"]
    assert [c.value for c in hoja[1]] == list(CABECERAS) and len(CABECERAS) == 16 and CABECERAS[-1] == "EMITIDA A"
    assert hoja.max_row == 13


def test_formulas_y_valores_guardados_coinciden(lleno):
    formulas, valores = abrir(lleno)["Facturas"], abrir(lleno, valores=True)["Facturas"]
    for fila, f in enumerate(buscar(lleno, Filtros()).facturas, 2):
        esperado = {"G": f.importe, "H": f.igv, "I": f.total, "J": f.detraccion, "K": 0, "L": f.neto}
        for col, valor in esperado.items():
            assert calcular(formulas, f"{col}{fila}") == valor, (f.numero, col)
            assert float(valores[f"{col}{fila}"].value) == pytest.approx(float(valor), abs=1e-9)
        assert str(formulas[f"I{fila}"].value).startswith("=") and str(formulas[f"L{fila}"].value).startswith("=")


def test_datos_de_una_fila(lleno):
    f = Filtros(numero="F001-0305")
    fila = [c.value for c in abrir(lleno, f)["Facturas"][2]]
    assert fila[0] == "F001-0305" and fila[1].date().isoformat() == "2026-11-05"
    assert fila[2:6] == ["ANDINA DE REDES Y SERVICIOS S.A.C.", 20000000001, "Servicio de internet, noviembre 2026", "DÓLARES"]
    assert fila[9] == "=I2*12%" and fila[12:] == [None, None, None, g.RECEPTOR[1]]


def test_diferencia_de_un_centimo_respeta_el_xml(almacen):
    f = leer_xml(g.xml(g.VALIDAS[0]))
    almacen.guardar_factura(replace(f, total=f.total + Decimal("0.01")), "a.xml")
    assert abrir(almacen)["Facturas"]["I2"].value == 1003.01


def test_textos_nunca_son_formulas(almacen):
    f = leer_xml(g.xml(g.VALIDAS[0]))
    almacen.guardar_factura(replace(f, conceptos=('=HYPERLINK("http://x","y")',), razon_legal="=1+1"), "a.xml")
    hoja = abrir(almacen)["Facturas"]
    assert hoja["E2"].data_type == hoja["C2"].data_type == "s"


def test_hoja_busqueda(lleno):
    texto = {a.value: b.value for a, b in abrir(lleno, Filtros(moneda="USD"))["Búsqueda"].iter_rows(max_col=2)}
    assert texto["Pregunta"] == "mi pregunta" and texto["Moneda"] == "Dólares"
    assert texto["Facturas encontradas"] == 6 and texto["Documentos para revisar, no incluidos"] == 0


def test_totales_solo_si_se_agrupa(lleno):
    assert abrir(lleno).sheetnames == ["Facturas", "Búsqueda"]
    f = Filtros(agrupar_por_proveedor=True)
    libro = abrir(lleno, f, valores=True)
    assert libro.sheetnames == ["Facturas", "Totales", "Búsqueda"]
    grupos = buscar(lleno, f).grupos
    filas = list(libro["Totales"].iter_rows(min_row=2, values_only=True))
    assert [(r[1], r[3]) for r in filas] == [(int(x.ruc), x.facturas) for x in grupos]
    assert [round(r[4], 2) for r in filas] == [float(x.total) for x in grupos]


def test_sin_resultados(almacen):
    assert abrir(almacen)["Facturas"].max_row == 1


def test_formato_como_la_hoja_de_trabajo(lleno):
    hoja = abrir(lleno)["Facturas"]
    for celda in hoja[2]:
        assert celda.font.name == "Aptos Narrow" and celda.font.scheme == "minor" and celda.alignment.vertical == "center"
        assert celda.alignment.horizontal == (None if celda.column_letter in "EF" else "center")
    assert hoja["C2"].alignment.wrap_text and hoja["B2"].number_format == "dd/mm/yyyy"


def test_el_alto_de_fila_deja_ver_todo_el_texto(almacen, carpeta):
    largo = replace(g.VALIDAS[0], lineas=(("Servicio de mantenimiento preventivo y correctivo de equipos " * 4, g.VALIDAS[0].lineas[0][1]),))
    (carpeta / "largo.xml").write_bytes(g.xml(largo))
    procesar(carpeta, almacen)
    hoja = abrir(almacen)["Facturas"]
    lineas = len(hoja["E2"].value) / hoja.column_dimensions["E"].width
    assert hoja.row_dimensions[2].height >= lineas * 11
    assert hoja.row_dimensions[2].height > 60


def abrir_con(almacen, columnas, filtros=Filtros()):
    datos = crear_excel(almacen, buscar(almacen, filtros), filtros, "", columnas)
    return openpyxl.load_workbook(io.BytesIO(datos))["Facturas"]


def test_solo_las_columnas_elegidas(lleno):
    hoja = abrir_con(lleno, ["numero", "receptor", "total", "neto"], Filtros(numero="F001-0305"))
    assert [c.value for c in hoja[1]] == ["NRO. DE FACTURA", "EMITIDA A", "IMPORTE TOTAL", "MONTO NETO"]
    # Sin las columnas de las que dependen, los montos van como valores.
    assert [c.value for c in hoja[2]] == ["F001-0305", g.RECEPTOR[1], 1003, 882.64]


def test_columnas_elegidas_conservan_las_formulas_posibles(lleno):
    hoja = abrir_con(lleno, ["importe", "igv", "total", "detraccion", "retencion", "neto"], Filtros(numero="F001-0305"))
    assert [c.value for c in hoja[2]][2:] == ["=A2+B2", "=C2*12%", 0, "=C2-D2-E2"]


def test_con_dos_monedas_los_montos_llevan_su_moneda(lleno):
    assert [c.value for c in abrir_con(lleno, ["numero", "total"])[1]] == ["NRO. DE FACTURA", "MONEDA", "IMPORTE TOTAL"]
    assert [c.value for c in abrir_con(lleno, ["numero", "fecha"])[1]] == ["NRO. DE FACTURA", "FECHA DE EMISIÓN"]
