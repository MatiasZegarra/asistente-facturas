"""Inicia la aplicación: python -m asistente"""
import json
import socket
import sys
import threading
import urllib.request
import webbrowser
from contextlib import contextmanager

import uvicorn
from fastapi import FastAPI

from .adaptadores.entrada.web.servidor import crear_app
from .adaptadores.salida.carpeta import CarpetaLocal
from .adaptadores.salida.excel.exportador import ExportadorExcel
from .adaptadores.salida.lectores.documentos import LectorLocal
from .adaptadores.salida.ollama.modelo import Ollama
from .adaptadores.salida.ollama.programa import encender
from .adaptadores.salida.sqlite.copias import copia_diaria
from .adaptadores.salida.sqlite.repositorio import RepositorioSQLite
from .aplicacion.interpretar import Interprete
from .configuracion import Configuracion, cargar


def construir(config: Configuracion) -> FastAPI:
    """Une las piezas: el único lugar que conoce todos los adaptadores de la aplicación."""
    config.carpeta_datos.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def abrir():
        repositorio = RepositorioSQLite(config.carpeta_datos / "facturas.db")
        try:
            yield repositorio
        finally:
            repositorio.cerrar()

    return crear_app(
        abrir=abrir,
        carpeta=CarpetaLocal(config.carpeta_facturas),
        lector=LectorLocal(),
        interprete=Interprete(Ollama(config.modelo) if config.modelo else None),
        exportador=ExportadorExcel(),
        puerto=config.puerto,
        demo=config.demo,
    )


def _ya_abierta(direccion: str) -> bool:
    """Si quien usa el puerto es esta misma aplicación."""
    try:
        sin_proxy = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with sin_proxy.open(f"{direccion}/api/estado", timeout=5) as r:
            return "facturas" in json.load(r)
    except (OSError, ValueError):
        return False


def main() -> None:
    config = cargar()
    direccion = f"http://127.0.0.1:{config.puerto}"
    navegador = "--sin-navegador" not in sys.argv
    with socket.socket() as prueba:
        ocupado = prueba.connect_ex(("127.0.0.1", config.puerto)) == 0
    if ocupado:
        if not _ya_abierta(direccion):
            sys.exit(f"Otro programa usa el puerto {config.puerto}. Cambia el puerto en config.json.")
        print(f"La aplicación ya estaba abierta en {direccion}")
        if navegador:
            webbrowser.open(direccion)
        return
    try:
        copia_diaria(config.carpeta_datos)
    except Exception as error:  # sin copia se puede trabajar, pero hay que saberlo
        print(f"ATENCIÓN: no se pudo hacer la copia de seguridad de hoy ({type(error).__name__}).")
    ia = encender() if config.modelo else None
    if navegador:
        threading.Timer(1, webbrowser.open, [direccion]).start()
    print(f"Asistente de facturas en {direccion}\nPuedes minimizar esta ventana. Para cerrar la aplicación, ciérrala.")
    try:
        uvicorn.run(construir(config), host="127.0.0.1", port=config.puerto, log_level="warning")
    finally:
        if ia:
            ia.terminate()


if __name__ == "__main__":
    main()
