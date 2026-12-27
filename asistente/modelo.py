"""Datos de una factura, iguales vengan del XML o del PDF."""
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

MONEDAS = {"USD": "Dólares", "PEN": "Soles"}


class DocumentoInvalido(Exception):
    """El documento no se puede usar. El mensaje es el motivo que ve la persona."""


class NoEsFactura(DocumentoInvalido):
    """Está bien fuera: es otro tipo de documento y no hay nada que corregir."""

    PREFIJO = "No es una factura: "

    def __init__(self, tipo: str):
        super().__init__(f"{self.PREFIJO}{tipo}.")


def normalizar_numero(numero: str) -> str:
    """F001-00000305 y F001-305 son la misma factura."""
    limpio = re.sub(r"\s+", "", numero).upper()
    serie, guion, correlativo = limpio.partition("-")
    return f"{serie}-{correlativo.lstrip('0') or '0'}" if guion else limpio


@dataclass(frozen=True, kw_only=True)
class Factura:
    ruc: str
    razon_legal: str
    numero: str
    fecha: date
    moneda: str
    importe: Decimal
    igv: Decimal
    total: Decimal
    pct_detraccion: Decimal  # fracción: 0.12 es 12 %
    conceptos: tuple[str, ...]
    origen: str  # "XML" o "PDF"
    retencion: bool = False
    receptor: str = ""  # a quién se emite; vacío si no se pudo leer

    @property
    def clave(self) -> str:
        return normalizar_numero(self.numero)

    @property
    def concepto(self) -> str:
        partes = [c if c[-1] in ".;:!?" else c + "." for c in self.conceptos[:-1]]
        return " ".join([*partes, *self.conceptos[-1:]])

    @property
    def detraccion(self) -> Decimal:
        return self.total * self.pct_detraccion

    @property
    def neto(self) -> Decimal:
        return self.total - self.detraccion

    def mismos_datos(self, otra: "Factura") -> bool:
        campos = ("ruc", "clave", "fecha", "moneda", "importe", "igv", "total", "pct_detraccion")
        return all(getattr(self, c) == getattr(otra, c) for c in campos)
