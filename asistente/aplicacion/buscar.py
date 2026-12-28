"""Caso de uso: buscar facturas y resumirlas."""
from ..dominio import busqueda
from ..dominio.busqueda import Filtros, Resultado
from .puertos import Repositorio


def buscar(repositorio: Repositorio, filtros: Filtros) -> Resultado:
    return busqueda.resumir(repositorio.buscar(filtros), filtros)


def describir(repositorio: Repositorio, filtros: Filtros) -> list[tuple[str, str]]:
    """Los filtros en palabras, para el Excel."""
    return busqueda.describir(filtros, {p["ruc"]: p["nombre"] for p in repositorio.proveedores()})
