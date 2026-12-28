"""Une las piezas reales, para que las pruebas no repitan cómo se conectan."""
from pathlib import Path

from asistente.adaptadores.salida.carpeta import CarpetaLocal
from asistente.adaptadores.salida.lectores.documentos import LectorLocal
from asistente.aplicacion import procesar as caso


def procesar(carpeta: Path, repositorio, progreso=None):
    return caso.procesar(CarpetaLocal(carpeta), LectorLocal(), repositorio, progreso)
