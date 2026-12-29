"""Lo que se guarda de cada factura y de cada archivo de la carpeta."""
from dataclasses import dataclass
from datetime import date

from .factura import Factura, NoEsFactura

TIPOS = (".xml", ".pdf")  # en este orden: cada PDF se une a un XML ya leído


@dataclass(frozen=True, kw_only=True)
class FacturaGuardada(Factura):
    id: int
    nombre_corto: str | None
    archivo: str
    cancelada: bool = False  # pagada, según lo marcó la persona
    fecha_pago: date | None = None

    @property
    def nombre(self) -> str:
        return self.nombre_corto or self.razon_legal


PENDIENTE = "Pendiente de volver a leer."


@dataclass(frozen=True)
class Archivo:
    """`motivo` explica por qué hay que revisarlo o, en un PDF leído, en qué no coincide con su XML."""

    ruta: str
    huella: str
    tipo: str
    estado: str
    motivo: str | None
    factura_id: int | None

    @property
    def por_releer(self) -> bool:
        """Su factura sigue siendo válida mientras se vuelve a leer con una versión nueva del lector."""
        return self.estado == "revisar" and self.factura_id is not None

    @property
    def ajeno(self) -> bool:
        """Es otro tipo de documento: está bien fuera y no hay que revisarlo."""
        return self.estado == "revisar" and self.factura_id is None and (self.motivo or "").startswith(NoEsFactura.PREFIJO)
