"""Inicia la aplicación: python -m asistente"""
import json
import socket
import sys
import threading
import urllib.request
import webbrowser

import uvicorn

from .configuracion import cargar
from .adaptadores.salida.sqlite.copias import copia_diaria
from .adaptadores.salida.ollama.programa import encender
from .servidor import crear_app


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
        uvicorn.run(crear_app(config), host="127.0.0.1", port=config.puerto, log_level="warning")
    finally:
        if ia:
            ia.terminate()


if __name__ == "__main__":
    main()
