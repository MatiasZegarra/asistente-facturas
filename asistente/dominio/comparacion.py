"""Compara un PDF con el XML de la misma factura."""
import re

from .factura import Factura


def diferencia(xml: Factura, pdf: Factura | None, texto: str) -> str | None:
    """En qué no coincide el PDF con el XML. Con un diseño desconocido solo se puede comprobar el total."""
    if pdf is None:
        con_comas = f"{xml.total:,.2f}"
        formas = {con_comas, con_comas.translate(str.maketrans(",.", ".,")), f"{xml.total:.2f}", f"{xml.total:.2f}".replace(".", ",")}
        if any(re.search(rf"(?<![\d.,]){re.escape(f)}(?!\d)", texto) for f in formas):
            return None
        return f"No encontré en el PDF el total que indica el XML ({con_comas})."
    monto = lambda v: f"{v:,.2f}"
    campos = {
        "fecha": ("fecha", lambda v: v.strftime("%d/%m/%Y")), "moneda": ("moneda", str), "importe": ("importe", monto),
        "igv": ("IGV", monto), "total": ("total", monto), "pct_detraccion": ("detracción", lambda v: f"{(v * 100).normalize():f}%"),
    }
    partes = [
        f"{nombre} {ver(getattr(pdf, c))} en el PDF y {ver(getattr(xml, c))} en el XML"
        for c, (nombre, ver) in campos.items() if getattr(pdf, c) != getattr(xml, c)
    ]
    return f"El PDF no coincide con el XML: {'; '.join(partes)}. Se usa el XML." if partes else None
