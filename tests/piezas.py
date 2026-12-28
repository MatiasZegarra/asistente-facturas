"""Une las piezas reales, para que las pruebas no repitan cómo se conectan."""
from datetime import datetime
from pathlib import Path

from asistente.adaptadores.salida.carpeta import CarpetaLocal
from asistente.adaptadores.salida.excel.exportador import ExportadorExcel
from asistente.adaptadores.salida.lectores.documentos import LectorLocal
from asistente.adaptadores.salida.ollama.modelo import OLLAMA, Ollama
from asistente.aplicacion import procesar as caso
from asistente.aplicacion.exportar import exportar
from asistente.aplicacion.interpretar import Interprete


def procesar(carpeta: Path, repositorio, progreso=None):
    return caso.procesar(CarpetaLocal(carpeta), LectorLocal(), repositorio, progreso)


def crear_excel(repositorio, filtros, pregunta, columnas=None) -> bytes:
    return exportar(repositorio, ExportadorExcel(), filtros, pregunta, datetime.now(), columnas)


def interprete(modelo: str, url: str = OLLAMA) -> Interprete:
    return Interprete(Ollama(modelo, url) if modelo else None)
