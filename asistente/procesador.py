"""Lee la carpeta de facturas y actualiza la base de datos solo con lo que cambió."""
import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from .almacen import Almacen
from .dominio.comparacion import diferencia
from .dominio.documento import PENDIENTE, TIPOS, Archivo
from .lector_general import leer_general
from .lector_pdf import leer_conocido, leer_texto, referencias
from .lector_xml import leer_xml
from .dominio.factura import DocumentoInvalido, Factura
from .tabla_pdf import leer_conceptos
from .dominio.validacion import motivo_revision

registro = logging.getLogger(__name__)
# Aumentar al mejorar la lectura de PDF: los ya guardados se vuelven a leer una vez.
VERSION_LECTOR = 3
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


def archivos_de(carpeta: Path) -> dict[str, Path]:
    """Ruta relativa de cada documento de la carpeta, en orden alfabético."""
    rutas = sorted(r for r in carpeta.rglob("*") if r.suffix.lower() in TIPOS and r.is_file())
    return {r.relative_to(carpeta).as_posix(): r for r in rutas}


def _contenido(ruta: Path) -> bytes | None:
    try:
        return ruta.read_bytes()
    except OSError:
        return None


def _huella(ruta: Path) -> str:
    datos = _contenido(ruta)
    return hashlib.sha256(datos).hexdigest() if datos is not None else ""


def _leer(ruta: Path) -> bytes:
    datos = _contenido(ruta)
    if datos is None:
        raise DocumentoInvalido(f"{NO_ABIERTO} Ciérralo en otros programas y vuelve a procesar.")
    return datos


@dataclass
class _Lote:
    almacen: Almacen
    presentes: dict
    # Facturas y nombres de los XML que quedaron para revisar: su PDF no debe entrar en su lugar.
    rechazadas: set = field(default_factory=set)

    def xml(self, ruta: Path, relativa: str, huella: str) -> bool:
        datos = _leer(ruta)
        try:
            factura = leer_xml(datos)
        except DocumentoInvalido:
            self.rechazadas.add(ruta.stem.casefold())
            raise
        previa = self.almacen.buscar_clave(factura)
        solo_pdf = previa is not None and previa.origen == "PDF"
        if motivo := motivo_revision(factura):
            self.rechazadas.add((factura.ruc, factura.clave))
            if solo_pdf:
                with self.almacen.transaccion():
                    self.almacen.liberar_factura(previa.id)
            raise DocumentoInvalido(motivo)
        if not solo_pdf:
            return self._guardar(factura, previa, relativa, huella)
        with self.almacen.transaccion():  # llegó el XML: reemplaza lo leído del PDF
            self.almacen.liberar_factura(previa.id)
            factura_id = self.almacen.guardar_factura(factura, relativa)
            self.almacen.guardar_archivo(Archivo(relativa, huella, "XML", "leido", None, factura_id))
        return False

    def pdf(self, ruta: Path, relativa: str, huella: str) -> bool:
        datos = _leer(ruta)
        texto = leer_texto(datos)
        exacta = factura = leer_conocido(texto)
        dudas = None
        if factura is None:
            try:
                factura = leer_general(texto)
            except DocumentoInvalido as error:
                dudas = error
        posibles = [(factura.ruc, factura.clave)] if factura else referencias(texto)
        previas = [p for r in posibles if (p := self.almacen.buscar_referencia(*r))]
        if previas and previas[0].origen == "XML":
            nota = diferencia(previas[0], exacta, texto)
            with self.almacen.transaccion():
                self._soltar(relativa, previas[0].id)
                self.almacen.guardar_archivo(Archivo(relativa, huella, "PDF", "leido", nota, previas[0].id))
            return False
        if ruta.stem.casefold() in self.rechazadas or self.rechazadas.intersection(posibles):
            raise DocumentoInvalido("Su XML también está para revisar. Corrígelo primero.")
        if dudas:
            raise dudas
        if motivo := motivo_revision(factura):
            raise DocumentoInvalido(motivo)
        if exacta is None and (conceptos := leer_conceptos(datos)):
            factura = replace(factura, conceptos=conceptos)
        return self._guardar(factura, previas[0] if previas else None, relativa, huella)

    def _soltar(self, relativa: str, salvo: int | None = None) -> None:
        """Quita la factura que se había leído antes de este mismo PDF, si no es la que resulta ahora."""
        archivo = next((a for a in self.almacen.archivos("revisar") if a.ruta == relativa and a.por_releer), None)
        if archivo and archivo.factura_id != salvo:
            anterior = next(iter(self.almacen.facturas("f.id = ?", (archivo.factura_id,))))
            if anterior.origen == "PDF" and anterior.archivo == relativa:
                self.almacen.liberar_factura(anterior.id)

    def _guardar(self, factura: Factura, previa, relativa: str, huella: str) -> bool:
        # Manda la lectura nueva si es del mismo archivo o si el anterior ya no está en la carpeta.
        relee = previa is not None and previa.archivo == relativa
        if previa and not relee and not previa.mismos_datos(factura):
            raise DocumentoInvalido(f"La factura {factura.numero} ya existe con datos distintos en {previa.archivo}.")
        with self.almacen.transaccion():
            self._soltar(relativa, previa.id if previa else None)
            if previa is None:
                factura_id = self.almacen.guardar_factura(factura, relativa)
            elif relee or previa.archivo not in self.presentes:
                factura_id = self.almacen.reemplazar_factura(previa.id, factura, relativa)
            else:
                factura_id = previa.id
            self.almacen.guardar_archivo(Archivo(relativa, huella, factura.origen, "leido", None, factura_id))
        return previa is None

    def procesar(self, ruta: Path, relativa: str, huella: str) -> bool:
        """Devuelve True si agregó una factura."""
        tipo = ruta.suffix[1:].upper()
        try:
            return (self.xml if tipo == "XML" else self.pdf)(ruta, relativa, huella)
        except DocumentoInvalido as error:
            motivo = str(error)
        except Exception as error:  # un archivo raro no debe detener a los demás
            # Sin el mensaje original: podría contener datos de la factura.
            registro.error("Fallo al leer %s (%s)", relativa, type(error).__name__)
            motivo = f"{INESPERADO} ({type(error).__name__})."
        if motivo.startswith(PASAJEROS) and any(a.ruta == relativa and a.por_releer for a in self.almacen.archivos("revisar")):
            return False  # se conserva lo ya leído y se reintenta la próxima vez
        with self.almacen.transaccion():
            self._soltar(relativa)
            self.almacen.guardar_archivo(Archivo(relativa, huella, tipo, "revisar", motivo, None))
        return False


def procesar(carpeta: Path, almacen: Almacen, progreso: Progreso | None = None) -> Resumen:
    if not carpeta.is_dir():
        raise FileNotFoundError(f"No existe la carpeta {carpeta}")
    presentes = {relativa: (r, _huella(r)) for relativa, r in archivos_de(carpeta).items()}
    conocidos = {a.ruta: a for a in almacen.archivos()}
    facturas = {f.id: f for f in almacen.facturas()}
    huellas = {h for _, h in presentes.values()}
    resumen = Resumen()

    for ruta, archivo in conocidos.items():
        if ruta not in presentes:
            if archivo.tipo == "PDF" and archivo.factura_id and facturas[archivo.factura_id].origen == "XML":
                almacen.olvidar_archivo(ruta)  # la factura sigue teniendo su XML
            elif archivo.estado == "leido" and archivo.huella not in huellas:
                resumen.ausentes.append(ruta)
        elif presentes[ruta][1] != archivo.huella and archivo.factura_id is not None:
            if facturas[archivo.factura_id].archivo == ruta:
                with almacen.transaccion():
                    almacen.liberar_factura(archivo.factura_id)

    lector_nuevo = almacen.version_lector < VERSION_LECTOR
    # Un PDF apartado solo puede resolverse si cambia un archivo, llega un XML o se quita uno rechazado.
    algo_cambio = any(
        (r.suffix.lower() == ".xml") if ruta not in conocidos else conocidos[ruta].huella != h for ruta, (r, h) in presentes.items()
    ) or any(a.estado == "revisar" and ruta not in presentes for ruta, a in conocidos.items())
    with almacen.transaccion():  # se anota antes de empezar, por si se interrumpe
        for a in almacen.archivos():
            if a.ruta in presentes and (a.tipo == "PDF" if lector_nuevo else algo_cambio and a.estado == "revisar" and not a.ajeno):
                almacen.volver_a_leer(a)
        almacen.version_lector = max(almacen.version_lector, VERSION_LECTOR)
        for f in almacen.facturas("f.origen = 'XML' AND f.receptor = ''"):  # guardadas antes de existir este dato
            if f.archivo in presentes:
                try:
                    almacen.poner_receptor(f.id, leer_xml(_leer(presentes[f.archivo][0])).receptor)
                except DocumentoInvalido:
                    pass  # se reintenta la próxima vez

    for archivo in almacen.archivos("revisar"):
        if archivo.ruta not in presentes:
            almacen.olvidar_archivo(archivo.ruta)

    def pendientes(tipo: str) -> list[tuple[str, Path, str]]:
        # Los XML apartados se releen siempre: es rápido y hay que saber qué facturas están rechazadas.
        listos = {
            a.ruta: a.huella for a in almacen.archivos()
            if a.estado == "leido" or (a.tipo == "PDF" and not a.motivo.startswith(PASAJEROS))
        }
        return [(ruta, r, h) for ruta, (r, h) in presentes.items() if r.suffix.lower() == tipo and listos.get(ruta) != h]

    lote = _Lote(almacen, presentes)
    xml_apartados = {a.ruta for a in almacen.archivos("revisar") if a.tipo == "XML"}
    hechos = 0
    for tipo in TIPOS:
        if tipo == ".pdf" and xml_apartados & {a.ruta for a in almacen.archivos("leido")}:
            with almacen.transaccion():  # un XML que antes falló ya se leyó: puede resolver su PDF
                for a in almacen.sin_leer():
                    if a.tipo == "PDF":
                        almacen.volver_a_leer(a)
        # Se consulta en cada vuelta: un XML nuevo o corregido hace releer su PDF.
        faltan = pendientes(tipo)
        cantidad = hechos + len(faltan) + (len(pendientes(".pdf")) if tipo == ".xml" else 0)
        for relativa, ruta, huella in faltan:
            hechos += 1
            if progreso:
                progreso(hechos, cantidad, ruta.name)
            resumen.nuevas += lote.procesar(ruta, relativa, huella)
    resumen.revisar = len(almacen.sin_leer())
    return resumen
