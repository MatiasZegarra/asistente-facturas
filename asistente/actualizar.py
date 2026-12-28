"""Trabajo de actualizar.bat: copia de seguridad, versión nueva y componentes. No sube nada."""
import socket
import subprocess
import sys
from datetime import datetime

from .configuracion import RAIZ, cargar
from .adaptadores.salida.sqlite.copias import copiar


def _git(*orden: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(RAIZ), *orden], capture_output=True, text=True, encoding="utf-8", errors="replace")


def main() -> None:
    config = cargar()
    with socket.socket() as prueba:
        if prueba.connect_ex(("127.0.0.1", config.puerto)) == 0:
            sys.exit("Cierra primero la ventana de la aplicación y vuelve a intentarlo.")
    if copia := copiar(config.carpeta_datos, f"{datetime.now():%Y-%m-%d-%H%M%S}"):
        print(f"Copia de seguridad: {copia}")
    componentes = RAIZ / "requirements.txt"
    antes, version = componentes.read_bytes(), _git("rev-parse", "HEAD").stdout
    antes = componentes.read_bytes()
    try:
        version = _git("rev-parse", "HEAD").stdout
        descarga = _git("pull", "--ff-only")
    except OSError:
        sys.exit("No encontré Git. Instálalo desde https://git-scm.com/download/win")
    if descarga.returncode:
        sys.exit(f"No se pudo descargar la versión nueva. Todo sigue como estaba.\n\n{descarga.stderr.strip()}")
    if componentes.read_bytes() != antes:
        orden = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--only-binary", ":all:", "-r", str(componentes)]
        if subprocess.run(orden).returncode:
            sys.exit("La versión nueva se descargó, pero faltan componentes. Revisa tu internet y abre instalar.bat.")
    print("Ya tenías la última versión." if _git("rev-parse", "HEAD").stdout == version else "Actualización terminada.")


if __name__ == "__main__":
    main()
