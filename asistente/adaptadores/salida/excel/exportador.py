"""Adaptador del puerto Exportador: crea el Excel con las 16 columnas de trabajo. Las dos últimas son el estatus y la fecha de pago."""
import io
import math
import textwrap
from datetime import datetime
from decimal import Decimal

import xlsxwriter

from ....dominio.busqueda import COLUMNAS, Filtros, Resultado

CABECERAS = (
    "NRO. DE FACTURA", "FECHA DE EMISIÓN", "RAZÓN SOCIAL", "RUC", "CONCEPTO", "MONEDA", "IMPORTE", "IGV",
    "IMPORTE TOTAL", "DETRACCIÓN (12%)", "RETENCIÓN", "MONTO NETO", "COMENTARIOS", "EMITIDA A",
    "ESTATUS", "FECHA DE PAGO",
)
ULTIMAS = ("estatus", "fecha_pago")  # siempre al final, aunque en la pantalla estén en otro lugar
MONTOS = {"importe", "igv", "total", "detraccion", "retencion", "neto"}
ANCHOS = (14, 12, 24, 13, 40, 10, 13, 12, 13, 13, 12, 13, 40, 28, 12, 12)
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


def _crear(resultado: Resultado, filtros: Filtros, busqueda: list[tuple[str, str | int]], columnas: list[str] | None) -> bytes:
    """Sin `columnas` se usa el formato completo de trabajo."""
    pedidas = columnas or COLUMNAS
    elegidas = [k for k in pedidas if k not in ULTIMAS] + [k for k in ULTIMAS if k in pedidas]
    if MONTOS & set(elegidas) and "moneda" not in elegidas and len({f.moneda for f in resultado.facturas}) > 1:
        elegidas.insert(next(i for i, k in enumerate(elegidas) if k in MONTOS), "moneda")  # sin ella los montos se confundirían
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
    datos_columna = {k: (texto, ancho) for k, texto, ancho in zip(COLUMNAS, CABECERAS, ANCHOS)}
    letra = {k: chr(ord("A") + c) for c, k in enumerate(elegidas)}
    for c, k in enumerate(elegidas):
        texto, ancho = datos_columna[k]
        hoja.set_column(c, c, ancho)
        hoja.write_string(0, c, texto, f_resaltado if texto in RESALTADAS else f_titulo)
    for i, f in enumerate(resultado.facturas, 1):
        n = i + 1  # número de fila en Excel

        def monto(c: int, valor: Decimal, formula: str = "", usa: tuple[str, ...] = ()) -> None:
            """Fórmula si están las columnas de las que depende; si no, el valor."""
            if formula and all(k in letra for k in usa):
                hoja.write_formula(i, c, "=" + formula.format(**{k: f"{letra[k]}{n}" for k in usa}), f_monto, float(valor))
            else:
                hoja.write_number(i, c, float(valor), f_monto)

        largos = {"nombre": f.nombre, "concepto": f.concepto, "receptor": f.receptor}
        hoja.set_row(i, _alto(*((texto, datos_columna[k][1]) for k, texto in largos.items() if k in letra), ("", 10)))
        for c, k in enumerate(elegidas):
            if k == "numero":
                hoja.write_string(i, c, f.numero, f_centro)
            elif k == "fecha":
                hoja.write_datetime(i, c, datetime.combine(f.fecha, datetime.min.time()), f_fecha)
            elif k in ("nombre", "receptor"):
                hoja.write_string(i, c, largos[k], f_nombre)
            elif k == "estatus" and f.cancelada:
                hoja.write_string(i, c, "CANCELADO", f_centro)
            elif k == "fecha_pago" and f.fecha_pago:
                hoja.write_datetime(i, c, datetime.combine(f.fecha_pago, datetime.min.time()), f_fecha)
            elif k == "ruc":
                hoja.write_number(i, c, int(f.ruc), f_entero)
            elif k == "concepto":
                hoja.write_string(i, c, f.concepto, f_texto)
            elif k == "moneda":
                hoja.write_string(i, c, MONEDA_EXCEL[f.moneda], f_texto)
            elif k in ("importe", "igv"):
                monto(c, getattr(f, k))
            elif k == "total":  # con diferencia de redondeo del emisor vale el total del XML
                monto(c, f.total, "{importe}+{igv}" if f.importe + f.igv == f.total else "", ("importe", "igv"))
            elif k == "detraccion":
                monto(c, f.detraccion, f"{{total}}*{_porcentaje(f.pct_detraccion)}" if f.pct_detraccion else "", ("total",))
            elif k == "retencion":
                monto(c, Decimal(0))
            elif k == "neto":
                monto(c, f.neto, "{total}-{detraccion}-{retencion}", ("total", "detraccion", "retencion"))
            else:
                hoja.write_blank(i, c, None, f_fecha if k == "fecha_pago" else f_centro)
    ultima = len(resultado.facturas) + 1
    hoja.autofilter(0, 0, ultima - 1, len(elegidas) - 1)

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
    f_izquierda = libro.add_format({**base, "num_format": "0", "align": "left"})
    for i, (nombre, valor) in enumerate(busqueda):
        hoja.set_row(i, _alto((nombre, 36), (str(valor), 60)))
        hoja.write_string(i, 0, nombre, f_texto)
        if isinstance(valor, int):
            hoja.write_number(i, 1, valor, f_izquierda)
        else:
            hoja.write_string(i, 1, valor, f_texto)
    libro.close()
    return salida.getvalue()


class ExportadorExcel:
    def crear(self, resultado: Resultado, filtros: Filtros, busqueda: list[tuple[str, str | int]], columnas: list[str] | None) -> bytes:
        return _crear(resultado, filtros, busqueda, columnas)
