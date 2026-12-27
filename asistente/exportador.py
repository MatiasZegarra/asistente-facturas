"""Crea el Excel con las 15 columnas de trabajo habituales y, al final, a quién se emite."""
import io
import math
import textwrap
from datetime import datetime
from decimal import Decimal

import xlsxwriter

from .almacen import Almacen
from .consultas import Filtros, Resultado, describir

CABECERAS = (
    "NRO. DE FACTURA", "FECHA DE EMISIÓN", "RAZÓN SOCIAL", "RUC", "CONCEPTO", "MONEDA", "IMPORTE", "IGV",
    "IMPORTE TOTAL", "DETRACCIÓN (12%)", "RETENCIÓN", "MONTO NETO", "ESTATUS", "FECHA DE PAGO", "COMENTARIOS",
    "EMITIDA A",
)
ANCHOS = (14, 12, 24, 13, 40, 10, 13, 12, 13, 13, 12, 13, 12, 12, 40, 28)
RESALTADAS = {"MONTO NETO", "FECHA DE PAGO"}
MONEDA_EXCEL = {"USD": "DÓLARES", "PEN": "SOLES"}
MONTO = '_-* #,##0.00_-;\\-* #,##0.00_-;_-* "-"??_-;_-@_-'


def _porcentaje(fraccion: Decimal) -> str:
    return f"{(fraccion * 100).normalize():f}%"


def _alto(*celdas: tuple[str, int]) -> float:
    """Alto de una fila para que quepan sus textos (texto, ancho de columna) en letra 8.

    Se fija porque no todos los programas ajustan solos el alto al abrir el archivo.
    """
    # Las mayúsculas ocupan más; se reserva espacio por si se usa una letra más ancha.
    lineas = max(
        len(textwrap.wrap(texto, max(1, math.floor(ancho * (0.9 if texto.isupper() else 1.05))))) or 1 for texto, ancho in celdas
    )
    return min(409, max(21.6, 11.5 * lineas + 6))


def crear_excel(almacen: Almacen, resultado: Resultado, filtros: Filtros, pregunta: str) -> bytes:
    salida = io.BytesIO()
    libro = xlsxwriter.Workbook(salida, {"in_memory": True, "excel_2023_theme": True})
    # La letra va ligada al tema, como en Excel: si falta, cada programa usa su equivalente.
    base = {"font_name": "Aptos Narrow", "font_scheme": "minor", "font_size": 9, "border": 1, "valign": "vcenter"}
    titulo = {**base, "font_size": 10, "bold": True, "align": "center", "text_wrap": True}
    f_titulo = libro.add_format(titulo)
    f_resaltado = libro.add_format({**titulo, "bg_color": "#D9F2D0"})
    f_texto = libro.add_format({**base, "font_size": 8, "text_wrap": True})
    f_centro = libro.add_format({**base, "text_wrap": True, "align": "center"})
    f_nombre = libro.add_format({**base, "font_size": 8, "text_wrap": True, "align": "center"})
    f_fecha = libro.add_format({**base, "num_format": "dd/mm/yyyy", "align": "center"})
    f_entero = libro.add_format({**base, "num_format": "0", "align": "center"})
    f_monto = libro.add_format({**base, "num_format": MONTO, "align": "center"})

    hoja = libro.add_worksheet("Facturas")
    hoja.hide_gridlines(2)
    hoja.freeze_panes(1, 1)
    hoja.set_row(0, 28)
    for c, (texto, ancho) in enumerate(zip(CABECERAS, ANCHOS)):
        hoja.set_column(c, c, ancho)
        hoja.write_string(0, c, texto, f_resaltado if texto in RESALTADAS else f_titulo)
    for i, f in enumerate(resultado.facturas, 1):
        n = i + 1  # número de fila en Excel
        hoja.set_row(i, _alto((f.nombre, ANCHOS[2]), (f.concepto, ANCHOS[4]), (f.receptor, ANCHOS[15])))
        hoja.write_string(i, 0, f.numero, f_centro)
        hoja.write_datetime(i, 1, datetime.combine(f.fecha, datetime.min.time()), f_fecha)
        hoja.write_string(i, 2, f.nombre, f_nombre)
        hoja.write_number(i, 3, int(f.ruc), f_entero)
        hoja.write_string(i, 4, f.concepto, f_texto)
        hoja.write_string(i, 5, MONEDA_EXCEL[f.moneda], f_texto)
        hoja.write_number(i, 6, float(f.importe), f_monto)
        hoja.write_number(i, 7, float(f.igv), f_monto)
        if f.importe + f.igv == f.total:
            hoja.write_formula(i, 8, f"=G{n}+H{n}", f_monto, float(f.total))
        else:  # diferencia de redondeo del emisor: vale el total del XML
            hoja.write_number(i, 8, float(f.total), f_monto)
        if f.pct_detraccion:
            hoja.write_formula(i, 9, f"=I{n}*{_porcentaje(f.pct_detraccion)}", f_monto, float(f.detraccion))
        else:
            hoja.write_number(i, 9, 0, f_monto)
        hoja.write_number(i, 10, 0, f_monto)
        hoja.write_formula(i, 11, f"=I{n}-J{n}-K{n}", f_monto, float(f.neto))
        for c in (12, 13, 14):
            hoja.write_blank(i, c, None, f_fecha if c == 13 else f_centro)
        hoja.write_string(i, 15, f.receptor, f_nombre)
    ultima = len(resultado.facturas) + 1
    hoja.autofilter(0, 0, ultima - 1, len(CABECERAS) - 1)

    if filtros.agrupar_por_proveedor:
        hoja = libro.add_worksheet("Totales")
        hoja.hide_gridlines(2)
        for c, (texto, ancho) in enumerate(
            (("RAZÓN SOCIAL", 30), ("RUC", 13), ("MONEDA", 10), ("FACTURAS", 10), ("IMPORTE TOTAL", 15), ("MONTO NETO", 15))
        ):
            hoja.set_column(c, c, ancho)
            hoja.write_string(0, c, texto, f_titulo)
        for i, t in enumerate(resultado.grupos, 1):
            n = i + 1
            rango = lambda col: f"Facturas!${col}$2:${col}${ultima}"
            criterio = f"{rango('D')},B{n},{rango('F')},C{n}"
            hoja.set_row(i, _alto((t.nombre, 30)))
            hoja.write_string(i, 0, t.nombre, f_nombre)
            hoja.write_number(i, 1, int(t.ruc), f_entero)
            hoja.write_string(i, 2, MONEDA_EXCEL[t.moneda], f_texto)
            hoja.write_formula(i, 3, f"=COUNTIFS({criterio})", f_entero, t.facturas)
            hoja.write_formula(i, 4, f"=SUMIFS({rango('I')},{criterio})", f_monto, float(t.total))
            hoja.write_formula(i, 5, f"=SUMIFS({rango('L')},{criterio})", f_monto, float(t.neto))

    hoja = libro.add_worksheet("Búsqueda")
    hoja.hide_gridlines(2)
    hoja.set_column(0, 0, 36)
    hoja.set_column(1, 1, 60)
    datos = [
        ("Pregunta", pregunta or "(sin texto: se usaron los menús)"),
        *describir(almacen, filtros),
        ("Facturas encontradas", len(resultado.facturas)),
        ("Documentos para revisar, no incluidos", len(almacen.sin_leer())),
        ("Creado el", datetime.now().strftime("%d/%m/%Y %H:%M")),
    ]
    f_izquierda = libro.add_format({**base, "num_format": "0", "align": "left"})
    for i, (nombre, valor) in enumerate(datos):
        hoja.set_row(i, _alto((nombre, 36), (str(valor), 60)))
        hoja.write_string(i, 0, nombre, f_texto)
        if isinstance(valor, int):
            hoja.write_number(i, 1, valor, f_izquierda)
        else:
            hoja.write_string(i, 1, valor, f_texto)
    libro.close()
    return salida.getvalue()
