"""Caso de uso: marcar varias facturas a la vez como canceladas, es decir, pagadas."""
from collections.abc import Iterable
from datetime import date

from .puertos import Repositorio

Clave = tuple[str, str]  # RUC y número normalizado


class FacturaInexistente(Exception):
    """Alguna de las facturas elegidas ya no está."""


def marcar_varias(repositorio: Repositorio, claves: Iterable[Clave], cancelada: bool, fecha: date | None = None) -> set[Clave]:
    """Todas o ninguna. Devuelve las que cambiaron: las que ya tenían ese estatus conservan su fecha."""
    with repositorio.transaccion():
        actuales = {(f.ruc, f.clave): f.cancelada for f in repositorio.facturas()}
        elegidas = set(claves)
        if elegidas - actuales.keys():
            raise FacturaInexistente
        cambian = {c for c in elegidas if actuales[c] != cancelada}
        for ruc, clave in cambian:
            repositorio.marcar_pago(ruc, clave, cancelada, fecha)
    return cambian
