"""Inicia la aplicación: python -m asistente"""
import socket
import sys
import threading
import webbrowser

import uvicorn

from .configuracion import cargar
from .servidor import crear_app


def main() -> None:
    config = cargar()
    direccion = f"http://127.0.0.1:{config.puerto}"
    with socket.socket() as prueba:
        if prueba.connect_ex(("127.0.0.1", config.puerto)) == 0:
            sys.exit(f"El puerto {config.puerto} ya está en uso. Quizá la aplicación ya está abierta en {direccion}")
    if "--sin-navegador" not in sys.argv:
        threading.Timer(1, webbrowser.open, [direccion]).start()
    print(f"Asistente de facturas en {direccion}\nPara cerrarlo, cierra esta ventana o pulsa Ctrl+C.")
    uvicorn.run(crear_app(config), host="127.0.0.1", port=config.puerto, log_level="warning")


main()
