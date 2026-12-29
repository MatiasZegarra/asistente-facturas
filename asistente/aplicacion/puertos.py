"""Lo que la aplicación necesita del exterior. Los adaptadores lo cumplen por su forma, sin heredar."""
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from ..dominio.busqueda import Filtros, Resultado
from ..dominio.documento import Archivo, FacturaGuardada
from ..dominio.factura import DocumentoInvalido, Factura


class Repositorio(Protocol):
    """Guarda las facturas, sus proveedores y el estado de cada archivo."""

    version_lector: int  # con qué versión del lector de PDF se procesó la carpeta por última vez

    def transaccion(self) -> AbstractContextManager[None]: ...

    # Facturas
    def facturas(self) -> list[FacturaGuardada]: ...
    def buscar(self, filtros: Filtros) -> list[FacturaGuardada]: ...
    def factura(self, factura_id: int) -> FacturaGuardada | None: ...
    def buscar_referencia(self, ruc: str, clave: str) -> FacturaGuardada | None: ...
    def sin_receptor(self) -> list[FacturaGuardada]: ...
    def guardar_factura(self, f: Factura, archivo: str) -> int: ...
    def reemplazar_factura(self, factura_id: int, f: Factura, archivo: str) -> int: ...
    def liberar_factura(self, factura_id: int) -> None: ...
    def poner_receptor(self, factura_id: int, receptor: str) -> None: ...
    def marcar_pago(self, ruc: str, clave: str, cancelada: bool, fecha: date | None) -> bool:
        """False si no existe esa factura."""

    # Archivos
    def archivos(self, estado: str | None = None) -> list[Archivo]: ...
    def sin_leer(self) -> list[Archivo]: ...
    def pdfs(self) -> dict[int, tuple[str, str | None]]: ...
    def guardar_archivo(self, a: Archivo) -> None: ...
    def olvidar_archivo(self, ruta: str) -> None: ...
    def volver_a_leer(self, archivo: Archivo) -> None: ...

    # Proveedores y conceptos
    def proveedores(self) -> list[dict]: ...
    def conceptos(self) -> list[str]: ...
    def poner_nombre_corto(self, ruc: str, nombre: str) -> bool: ...


class Carpeta(Protocol):
    """Los documentos de la persona. Cada archivo se nombra por su ruta relativa, con «/»."""

    nombre: str  # como la conoce la persona, para los avisos

    def existe(self) -> bool: ...
    def archivos(self) -> list[str]: ...
    def leer(self, archivo: str) -> bytes | None:
        """None si no se puede abrir."""
    def ubicar(self, archivo: str) -> str | None:
        """Ruta completa, o None si no existe o está fuera de la carpeta."""


@dataclass(frozen=True)
class LecturaPdf:
    exacta: Factura | None  # leída con un diseño conocido
    factura: Factura | None  # la exacta o, si no hay, la del lector general
    dudas: DocumentoInvalido | None  # por qué el lector general no la pudo leer
    posibles: list[tuple[str, str]]  # RUC y clave con los que buscar su XML
    texto: str


class LectorDocumentos(Protocol):
    """Convierte documentos en facturas. Si no puede, lanza DocumentoInvalido con el motivo."""

    version: int  # aumenta al mejorar la lectura de PDF

    def leer_xml(self, datos: bytes) -> Factura: ...
    def leer_pdf(self, datos: bytes) -> LecturaPdf: ...
    def leer_conceptos(self, datos: bytes) -> tuple[str, ...]: ...


class SinIA(Exception):
    """El modelo no está disponible en este equipo."""


class RespuestaInvalida(Exception):
    """El modelo respondió algo que no se puede usar."""


class ModeloIA(Protocol):
    """Un modelo que se ejecuta en este equipo. Lanza SinIA o RespuestaInvalida."""

    def completar(self, instrucciones: str, texto: str, esquema: dict) -> dict: ...


class Exportador(Protocol):
    """Crea el archivo que se descarga."""

    def crear(self, resultado: Resultado, filtros: Filtros, busqueda: list[tuple[str, str | int]], columnas: list[str] | None) -> bytes:
        """`busqueda` explica qué se buscó. Sin `columnas` se usa el formato completo."""
