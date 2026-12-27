"""Lee la descripción de cada línea de un PDF usando las líneas verticales que dibujan su tabla."""
import io
import re

import pdfplumber

from .almacen import plano

PAGINAS = 20
DINERO = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2,}$")
TITULO = re.compile(r"(?:descripcion|detalle|concepto)\b")
# Títulos de las demás columnas: si hay tres juntos, es la cabecera aunque no diga «descripción».
OTROS_TITULOS = re.compile(r"(?:codigo|cant|cantidad|importe|valor|precio|und|unidad|dscto|descuento)\b")
PIE = re.compile(r"^son\b|\bop\b\.?|\boperacion|\bgravad|\bi\.?\s?g\.?\s?v\b|\btotal\b")
RENGLON = 3  # puntos de diferencia entre palabras de un mismo renglón


def _renglones(palabras: list[dict]) -> list[list[dict]]:
    salida: list[list[dict]] = []
    for p in sorted(palabras, key=lambda p: p["top"]):
        if salida and p["top"] - salida[-1][0]["top"] <= RENGLON:
            salida[-1].append(p)
        else:
            salida.append([p])
    return [sorted(r, key=lambda p: p["x0"]) for r in salida]


def _texto(renglon: list[dict]) -> str:
    return " ".join(p["text"] for p in renglon)


def _columna(palabras: list[dict], bordes: list[dict]) -> tuple[float, float, float, float] | None:
    """Izquierda, derecha, inicio y fin de la columna de la descripción."""
    for renglon in _renglones(palabras):
        titulo = next((p for p in renglon if TITULO.match(plano(p["text"]))), None)
        if len({m[0] for p in renglon if (m := OTROS_TITULOS.match(plano(p["text"])))}) < (1 if titulo else 3):
            continue
        base = max(p["bottom"] for p in renglon)
        cerca = [b for b in bordes if b["top"] <= base + 10 and b["bottom"] >= base + 5]
        xs = sorted({round(b["x0"]) for b in cerca})
        columnas = list(zip(xs, xs[1:]))
        if titulo:
            centro = (titulo["x0"] + titulo["x1"]) / 2
            columnas = [c for c in columnas if c[0] <= centro <= c[1]]
        if columnas:
            izquierda, derecha = max(columnas, key=lambda c: c[1] - c[0])
            return izquierda, derecha, base, max(b["bottom"] for b in bordes if abs(b["x0"] - izquierda) <= 1)
    return None


def _de_pagina(pagina) -> list[str]:
    palabras = pagina.extract_words()
    columna = _columna(palabras, [b for b in pagina.edges if b["orientation"] == "v"])
    if not columna:
        return []
    izquierda, derecha, inicio, fin = columna
    dentro = lambda p: izquierda <= (p["x0"] + p["x1"]) / 2 <= derecha
    debajo = [p for p in palabras if inicio - 1 < p["top"] < fin]
    otras = _renglones([p for p in debajo if not dentro(p)])
    con_monto = [r for r in otras if any(DINERO.search(p["text"]) for p in r)]
    pie = [r for r in otras if PIE.search(plano(_texto(r))) and (r in con_monto or plano(_texto(r)).startswith("son"))]
    fin = min((r[0]["top"] - RENGLON for r in pie), default=fin)
    montos = [min(p["top"] for p in r) for r in con_monto if r[0]["top"] < fin]
    textos = [(r[0]["top"], _texto(r)) for r in _renglones([p for p in debajo if dentro(p) and p["top"] < fin])]
    if not montos or not textos:
        return []
    # Cada renglón va con su monto: el último de arriba o, si los montos están centrados, el más cercano.
    arriba = montos[0] <= textos[0][0] + RENGLON
    lineas: dict[float, list[str]] = {}
    for y, texto in textos:
        previos = [m for m in montos if m <= y + RENGLON]
        lineas.setdefault(previos[-1] if arriba and previos else min(montos, key=lambda m: abs(m - y)), []).append(texto)
    return [" ".join(partes) for partes in lineas.values()]


def leer_conceptos(datos: bytes) -> tuple[str, ...]:
    """Vacío si el PDF no dibuja la tabla con líneas o no se reconoce."""
    try:
        with pdfplumber.open(io.BytesIO(datos)) as documento:
            return tuple(c for p in documento.pages[:PAGINAS] for c in _de_pagina(p))
    except Exception:  # el concepto es un complemento: no debe impedir leer la factura
        return ()
