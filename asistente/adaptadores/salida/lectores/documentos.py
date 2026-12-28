"""Adaptador del puerto LectorDocumentos: reúne los lectores de XML y PDF."""
from ....aplicacion.puertos import LecturaPdf
from ....dominio.factura import DocumentoInvalido, Factura
from .general import leer_general
from .pdf import leer_conocido, leer_texto, referencias
from .tabla import leer_conceptos
from .xml import leer_xml

# Aumentar al mejorar la lectura de PDF: los ya guardados se vuelven a leer una vez.
VERSION_LECTOR = 3


class LectorLocal:
    @property
    def version(self) -> int:
        return VERSION_LECTOR

    def leer_xml(self, datos: bytes) -> Factura:
        return leer_xml(datos)

    def leer_pdf(self, datos: bytes) -> LecturaPdf:
        texto = leer_texto(datos)
        exacta = factura = leer_conocido(texto)
        dudas = None
        if factura is None:
            try:
                factura = leer_general(texto)
            except DocumentoInvalido as error:
                dudas = error
        posibles = [(factura.ruc, factura.clave)] if factura else referencias(texto)
        return LecturaPdf(exacta, factura, dudas, posibles, texto)

    def leer_conceptos(self, datos: bytes) -> tuple[str, ...]:
        return leer_conceptos(datos)
