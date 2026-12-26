"""Enciende e instala Ollama, el programa que ejecuta la IA en este equipo."""
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

PUERTO = 11434
# Solo este equipo puede usarla, y sin las funciones en la nube de Ollama.
ENTORNO = {"OLLAMA_HOST": f"127.0.0.1:{PUERTO}", "OLLAMA_NO_CLOUD": "1"}


def programa() -> str | None:
    if hallado := shutil.which("ollama"):
        return hallado
    # Recién instalado, Windows aún no lo incluye en la ruta de esta ventana.
    windows = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return str(windows) if windows.is_absolute() and windows.exists() else None


def encendida() -> bool:
    with socket.socket() as prueba:
        prueba.settimeout(1)
        return prueba.connect_ex(("127.0.0.1", PUERTO)) == 0


def encender() -> subprocess.Popen | None:
    """La enciende si está instalada y apagada. Devuelve el proceso para cerrarlo al terminar."""
    if encendida() or not (ruta := programa()):
        return None
    return subprocess.Popen(
        [ruta, "serve"], env=os.environ | ENTORNO, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )


def descargar(modelo: str) -> bool:
    ruta = programa()
    if not ruta:
        return False
    proceso = encender()
    try:
        for _ in range(60):
            if encendida():
                return subprocess.run([ruta, "pull", modelo], env=os.environ | ENTORNO).returncode == 0
            time.sleep(0.5)
        return False
    finally:
        if proceso:
            proceso.terminate()
