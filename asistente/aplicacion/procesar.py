"""Caso de uso: leer la carpeta de facturas y actualizar lo guardado solo con lo que cambió."""
import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from posixpath import basename, splitext

from ..dominio.comparacion import diferencia
from ..dominio.documento import PENDIENTE, TIPOS, Archivo
from ..dominio.factura import DocumentoInvalido, Factura
from ..dominio.validacion import motivo_revision
from .puertos import Carpeta, LectorDocumentos, Repositorio

registro = logging.getLogger(__name__)
NO_ABIERTO = "No se pudo abrir el archivo."
INESPERADO = "Error inesperado al leerlo"
# Con el mismo archivo podrían dar otro resultado: se reintentan siempre.
PASAJEROS = (PENDIENTE, NO_ABIERTO, INESPERADO)
Progreso = Callable[[int, int, str], None]


@dataclass
class Resumen:
    nuevas: int = 0
    revisar: int = 0
    ausentes: list[str] = field(default_factory=list)  # borrados de la carpeta, con su factura conservada


def _tipo(relativa: str) -> str:
    return splitext(relativa)[1].lower()


def _nombre(relativa: str) -> str:
    """Sin carpeta ni extensión: un XML y su PDF suelen llamarse igual."""
    return splitext(basename(relativa))[0].casefold()


def _huella(datos: bytes | None) -> str:
    return hashlib.sha256(datos).hexdigest() if datos is not None else ""


@dataclass
class _Lote:
    carpeta: Carpeta
    lector: LectorDocumentos
    repositorio: Repositorio
    presentes: dict[str, str]  # ruta relativa -> huella
    # Facturas y nombres de los XML que quedaron para revisar: su PDF no debe entrar en su lugar.
    rechazadas: set = field(default_factory=set)

    def abrir(self, relativa: str) -> bytes:
        datos = self.carpeta.leer(relativa)
        if datos is None:
            raise DocumentoInvalido(f"{NO_ABIERTO} Ciérralo en otros programas y vuelve a procesar.")
        return datos

    def xml(self, relativa: str, huella: str) -> bool:
        datos = self.abrir(relativa)
        try:
            factura = self.lector.leer_xml(datos)
        except DocumentoInvalido:
            self.rechazadas.add(_nombre(relativa))
            raise
        previa = self.repositorio.buscar_referencia(factura.ruc, factura.clave)
        solo_pdf = previa is not None and previa.origen == "PDF"
        if motivo := motivo_revision(factura):
            self.rechazadas.add((factura.ruc, factura.clave))
            if solo_pdf:
                with self.repositorio.transaccion():
                    self.repositorio.liberar_factura(previa.id)
            raise DocumentoInvalido(motivo)
        if not solo_pdf:
            return self._guardar(factura, previa, relativa, huella)
        with self.repositorio.transaccion():  # llegó el XML: reemplaza lo leído del PDF
            self.repositorio.liberar_factura(previa.id)
            factura_id = self.repositorio.guardar_factura(factura, relativa)
            self.repositorio.guardar_archivo(Archivo(relativa, huella, "XML", "leido", None, factura_id))
        return False

    def pdf(self, relativa: str, huella: str) -> bool:
        datos = self.abrir(relativa)
        lectura = self.lector.leer_pdf(datos)
        factura = lectura.factura
        previas = [p for r in lectura.posibles if (p := self.repositorio.buscar_referencia(*r))]
        if previas and previas[0].origen == "XML":
            nota = diferencia(previas[0], lectura.exacta, lectura.texto)
            with self.repositorio.transaccion():
                self._soltar(relativa, previas[0].id)
                self.repositorio.guardar_archivo(Archivo(relativa, huella, "PDF", "leido", nota, previas[0].id))
            return False
        if _nombre(relativa) in self.rechazadas or self.rechazadas.intersection(lectura.posibles):
            raise DocumentoInvalido("Su XML también está para revisar. Corrígelo primero.")
        if lectura.dudas:
            raise lectura.dudas
        if motivo := motivo_revision(factura):
            raise DocumentoInvalido(motivo)
        if lectura.exacta is None and (conceptos := self.lector.leer_conceptos(datos)):
            factura = replace(factura, conceptos=conceptos)
        return self._guardar(factura, previas[0] if previas else None, relativa, huella)

    def _soltar(self, relativa: str, salvo: int | None = None) -> None:
        """Quita la factura que se había leído antes de este mismo PDF, si no es la que resulta ahora."""
        archivo = next((a for a in self.repositorio.archivos("revisar") if a.ruta == relativa and a.por_releer), None)
        if archivo and archivo.factura_id != salvo:
            anterior = self.repositorio.factura(archivo.factura_id)
            if anterior.origen == "PDF" and anterior.archivo == relativa:
                self.repositorio.liberar_factura(anterior.id)

    def _guardar(self, factura: Factura, previa, relativa: str, huella: str) -> bool:
        # Manda la lectura nueva si es del mismo archivo o si el anterior ya no está en la carpeta.
        relee = previa is not None and previa.archivo == relativa
        if previa and not relee and not previa.mismos_datos(factura):
            raise DocumentoInvalido(f"La factura {factura.numero} ya existe con datos distintos en {previa.archivo}.")
        with self.repositorio.transaccion():
            self._soltar(relativa, previa.id if previa else None)
            if previa is None:
                factura_id = self.repositorio.guardar_factura(factura, relativa)
            elif relee or previa.archivo not in self.presentes:
                factura_id = self.repositorio.reemplazar_factura(previa.id, factura, relativa)
            else:
                factura_id = previa.id
            self.repositorio.guardar_archivo(Archivo(relativa, huella, factura.origen, "leido", None, factura_id))
        return previa is None

    def procesar(self, relativa: str, huella: str) -> bool:
        """Devuelve True si agregó una factura."""
        tipo = _tipo(relativa)[1:].upper()
        try:
            return (self.xml if tipo == "XML" else self.pdf)(relativa, huella)
        except DocumentoInvalido as error:
            motivo = str(error)
        except Exception as error:  # un archivo raro no debe detener a los demás
            # Sin el mensaje original: podría contener datos de la factura.
            registro.error("Fallo al leer %s (%s)", relativa, type(error).__name__)
            motivo = f"{INESPERADO} ({type(error).__name__})."
        if motivo.startswith(PASAJEROS) and any(a.ruta == relativa and a.por_releer for a in self.repositorio.archivos("revisar")):
            return False  # se conserva lo ya leído y se reintenta la próxima vez
        with self.repositorio.transaccion():
            self._soltar(relativa)
            self.repositorio.guardar_archivo(Archivo(relativa, huella, tipo, "revisar", motivo, None))
        return False


def procesar(carpeta: Carpeta, lector: LectorDocumentos, repositorio: Repositorio, progreso: Progreso | None = None) -> Resumen:
    if not carpeta.existe():
        raise FileNotFoundError(f"No existe la carpeta {carpeta.nombre}")
    presentes = {relativa: _huella(carpeta.leer(relativa)) for relativa in carpeta.archivos()}
    conocidos = {a.ruta: a for a in repositorio.archivos()}
    facturas = {f.id: f for f in repositorio.facturas()}
    huellas = set(presentes.values())
    resumen = Resumen()
    lote = _Lote(carpeta, lector, repositorio, presentes)

    for ruta, archivo in conocidos.items():
        if ruta not in presentes:
            if archivo.tipo == "PDF" and archivo.factura_id and facturas[archivo.factura_id].origen == "XML":
                repositorio.olvidar_archivo(ruta)  # la factura sigue teniendo su XML
            elif archivo.estado == "leido" and archivo.huella not in huellas:
                resumen.ausentes.append(ruta)
        elif presentes[ruta] != archivo.huella and archivo.factura_id is not None:
            if facturas[archivo.factura_id].archivo == ruta:
                with repositorio.transaccion():
                    repositorio.liberar_factura(archivo.factura_id)

    lector_nuevo = repositorio.version_lector < lector.version
    # Un PDF apartado solo puede resolverse si cambia un archivo, llega un XML o se quita uno rechazado.
    algo_cambio = any(
        _tipo(ruta) == ".xml" if ruta not in conocidos else conocidos[ruta].huella != h for ruta, h in presentes.items()
    ) or any(a.estado == "revisar" and ruta not in presentes for ruta, a in conocidos.items())
    with repositorio.transaccion():  # se anota antes de empezar, por si se interrumpe
        for a in repositorio.archivos():
            if a.ruta in presentes and (a.tipo == "PDF" if lector_nuevo else algo_cambio and a.estado == "revisar" and not a.ajeno):
                repositorio.volver_a_leer(a)
        repositorio.version_lector = max(repositorio.version_lector, lector.version)
        for f in repositorio.sin_receptor():
            if f.archivo in presentes:
                try:
                    repositorio.poner_receptor(f.id, lector.leer_xml(lote.abrir(f.archivo)).receptor)
                except DocumentoInvalido:
                    pass  # se reintenta la próxima vez

    for archivo in repositorio.archivos("revisar"):
        if archivo.ruta not in presentes:
            repositorio.olvidar_archivo(archivo.ruta)

    def pendientes(tipo: str) -> list[tuple[str, str]]:
        # Los XML apartados se releen siempre: es rápido y hay que saber qué facturas están rechazadas.
        listos = {
            a.ruta: a.huella for a in repositorio.archivos()
            if a.estado == "leido" or (a.tipo == "PDF" and not a.motivo.startswith(PASAJEROS))
        }
        return [(ruta, h) for ruta, h in presentes.items() if _tipo(ruta) == tipo and listos.get(ruta) != h]

    xml_apartados = {a.ruta for a in repositorio.archivos("revisar") if a.tipo == "XML"}
    hechos = 0
    for tipo in TIPOS:
        if tipo == ".pdf" and xml_apartados & {a.ruta for a in repositorio.archivos("leido")}:
            with repositorio.transaccion():  # un XML que antes falló ya se leyó: puede resolver su PDF
                for a in repositorio.sin_leer():
                    if a.tipo == "PDF":
                        repositorio.volver_a_leer(a)
        # Se consulta en cada vuelta: un XML nuevo o corregido hace releer su PDF.
        faltan = pendientes(tipo)
        cantidad = hechos + len(faltan) + (len(pendientes(".pdf")) if tipo == ".xml" else 0)
        for relativa, huella in faltan:
            hechos += 1
            if progreso:
                progreso(hechos, cantidad, basename(relativa))
            resumen.nuevas += lote.procesar(relativa, huella)
    resumen.revisar = len(repositorio.sin_leer())
    return resumen
