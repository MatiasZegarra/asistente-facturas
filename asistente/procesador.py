"""Lee la carpeta de facturas y actualiza la base de datos solo con lo que cambió."""
import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .almacen import Almacen, Archivo
from .lector_xml import leer_xml
from .modelo import DocumentoInvalido
from .validacion import motivo_revision

registro = logging.getLogger(__name__)
TIPOS = {".xml"}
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


def _leer(ruta: Path):
    datos = _contenido(ruta)
    if datos is None:
        raise DocumentoInvalido("No se pudo abrir el archivo. Ciérralo en otros programas y vuelve a procesar.")
    factura = leer_xml(datos)
    if motivo := motivo_revision(factura):
        raise DocumentoInvalido(motivo)
    return factura


def _procesar_uno(ruta: Path, relativa: str, huella: str, almacen: Almacen, presentes) -> bool:
    """Devuelve True si agregó una factura."""
    tipo = ruta.suffix[1:].upper()
    try:
        factura = _leer(ruta)
        previa = almacen.buscar_clave(factura)
        if previa and not previa.mismos_datos(factura):
            raise DocumentoInvalido(f"La factura {factura.numero} ya existe con datos distintos en {previa.archivo}.")
    except DocumentoInvalido as error:
        almacen.guardar_archivo(Archivo(relativa, huella, tipo, "revisar", str(error), None))
        return False
    except Exception as error:  # un archivo raro no debe detener a los demás
        # Sin el mensaje original: podría contener datos de la factura.
        registro.error("Fallo al leer %s (%s)", relativa, type(error).__name__)
        motivo = f"Error inesperado al leerlo ({type(error).__name__})."
        almacen.guardar_archivo(Archivo(relativa, huella, tipo, "revisar", motivo, None))
        return False
    with almacen.transaccion():
        factura_id = previa.id if previa else almacen.guardar_factura(factura, relativa)
        if previa and previa.archivo not in presentes:
            almacen.cambiar_archivo_origen(factura_id, relativa)
        almacen.guardar_archivo(Archivo(relativa, huella, tipo, "leido", None, factura_id))
    return previa is None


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
            if archivo.estado == "leido" and archivo.huella not in huellas:
                resumen.ausentes.append(ruta)
        elif presentes[ruta][1] != archivo.huella and archivo.factura_id is not None:
            if facturas[archivo.factura_id].archivo == ruta:
                with almacen.transaccion():
                    almacen.liberar_factura(archivo.factura_id)

    for archivo in almacen.archivos("revisar"):
        if archivo.ruta not in presentes:
            almacen.olvidar_archivo(archivo.ruta)

    # Lo pendiente de revisión se reintenta: puede resolverse al cambiar otro archivo.
    leidos = {a.ruta: a.huella for a in almacen.archivos("leido")}
    por_leer = [(ruta, r, h) for ruta, (r, h) in presentes.items() if leidos.get(ruta) != h]
    for i, (relativa, ruta, huella) in enumerate(por_leer, 1):
        if progreso:
            progreso(i, len(por_leer), ruta.name)
        resumen.nuevas += _procesar_uno(ruta, relativa, huella, almacen, presentes)
    resumen.revisar = len(almacen.archivos("revisar"))
    return resumen
