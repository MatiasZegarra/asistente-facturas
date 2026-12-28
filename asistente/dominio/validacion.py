"""Decide si una factura leída es fiable o necesita revisión."""
import re
from decimal import Decimal

from .factura import MONEDAS, Factura

TOLERANCIA = Decimal("0.02")
CENTIMO = Decimal("0.01")


def motivo_revision(f: Factura) -> str | None:
    if not re.fullmatch(r"\d{11}", f.ruc):
        return "El RUC del emisor no tiene 11 dígitos."
    if f.moneda not in MONEDAS:
        return f"Moneda no admitida: {f.moneda}."
    montos = (f.importe, f.igv, f.total)
    if any(m < 0 for m in montos):
        return "Tiene un monto negativo."
    if any(m != m.quantize(CENTIMO) for m in montos):
        return "Tiene montos con más de dos decimales."
    if not 0 <= f.pct_detraccion < 1:
        return "El porcentaje de detracción no es posible."
    if abs(f.importe + f.igv - f.total) > TOLERANCIA:
        return f"El importe más el IGV ({f.importe + f.igv:,.2f}) no da el total ({f.total:,.2f})."
    if f.retencion:
        return "Indica una retención, y su regla de cálculo aún no está definida."
    return None
