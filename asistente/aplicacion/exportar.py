"""Caso de uso: buscar facturas y entregarlas en un archivo."""
from datetime import datetime

from ..dominio.busqueda import Filtros
from .buscar import buscar, describir
from .puertos import Exportador, Repositorio


def exportar(
    repositorio: Repositorio, exportador: Exportador, filtros: Filtros, pregunta: str, ahora: datetime, columnas: list[str] | None = None
) -> bytes:
    resultado = buscar(repositorio, filtros)
    busqueda = [
        ("Pregunta", pregunta or "(sin texto: se usaron los menús)"),
        *describir(repositorio, filtros),
        ("Facturas encontradas", len(resultado.facturas)),
        ("Documentos para revisar, no incluidos", len(repositorio.sin_leer())),
        ("Creado el", ahora.strftime("%d/%m/%Y %H:%M")),
    ]
    # La hoja de totales por proveedor suma columnas del formato completo.
    return exportador.crear(resultado, filtros, busqueda, None if filtros.agrupar_por_proveedor else columnas)
