"""Preguntas de instalar.bat. Se puede repetir: propone lo que ya estaba elegido."""
import json
import os
import subprocess
import sys
from pathlib import Path

from .adaptadores.salida.ollama import programa as ia_local
from .adaptadores.salida.sqlite.repositorio import RepositorioSQLite
from .configuracion import RAIZ, Configuracion, cargar
from .adaptadores.salida.excel.nombres import leer_nombres

NUBES = ("onedrive", "dropbox", "google drive", "googledrive", "icloud")


def en_la_nube(ruta: Path) -> bool:
    """Si la carpeta se sincroniza con internet, según su nombre o las variables de OneDrive."""
    ruta = ruta.resolve()
    raices = [Path(os.environ[v]).resolve() for v in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial") if os.environ.get(v)]
    return any(ruta.is_relative_to(r) for r in raices) or any(p.casefold().startswith(NUBES) for p in ruta.parts)


def _ruta(texto: str) -> Path | None:
    """Acepta rutas arrastradas a la ventana, que llegan entre comillas."""
    limpio = texto.strip().strip("\"'").strip()
    return Path(os.path.expandvars(limpio)).expanduser() if limpio else None


def _si(pregunta: str) -> bool:
    while True:
        respuesta = input(f"{pregunta} (s/n): ").strip().casefold()
        if respuesta in ("s", "si", "sí", "n", "no"):
            return respuesta[0] == "s"


def _carpeta_facturas(actual: Path | None) -> Path | None:
    print("\n1. CARPETA DE FACTURAS")
    print("Arrastra aquí la carpeta con tus PDF y XML, o escribe su ruta, y pulsa Enter.")
    print(f"Solo Enter: seguir usando {actual}" if actual else "Solo Enter: probar con facturas ficticias.")
    while True:
        ruta = _ruta(input("> ")) or actual
        if ruta is None:
            return None
        if not ruta.is_dir():
            print("No encuentro esa carpeta. Inténtalo otra vez.")
        elif not en_la_nube(ruta) or _si("ATENCIÓN: esa carpeta parece sincronizarse con internet (OneDrive u otro). ¿Usarla de todos modos?"):
            return ruta.resolve()


def _carpeta_datos() -> Path:
    vecina = RAIZ.parent / "asistente-facturas-datos"
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / vecina.name if local and en_la_nube(vecina) else vecina


def _nombres(datos: Path) -> None:
    print("\n2. NOMBRES CORTOS DE PROVEEDORES")
    print("Arrastra aquí tu Excel para tomar de él los nombres. Solo se lee. Solo Enter: omitir.")
    while ruta := _ruta(input("> ")):
        try:
            nombres = leer_nombres(ruta)
        except Exception as error:  # Excel abierto, protegido, de otro tipo…
            print(f"No pude leerlo ({type(error).__name__}). Ciérralo en Excel e inténtalo otra vez, o pulsa Enter.")
            continue
        if not nombres:
            print("No encontré las columnas RUC y RAZÓN SOCIAL. Prueba con otro archivo o pulsa Enter.")
            continue
        datos.mkdir(parents=True, exist_ok=True)
        almacen = RepositorioSQLite(datos / "facturas.db")
        try:
            print(f"{almacen.nombres_iniciales(nombres)} nombres guardados. Los que ya habías puesto no cambian.")
        finally:
            almacen.cerrar()
        return


def _ia(modelo: str) -> bool:
    print("\n3. IA LOCAL (OPCIONAL)")
    print("Ayuda con preguntas poco comunes. Ocupa unos 2.5 GB más Ollama. Sin ella, todo lo demás funciona igual.")
    if not _si("¿Quieres instalarla?"):
        return False
    if not ia_local.programa():
        if sys.platform != "win32" or not _si("Falta el programa Ollama. ¿Lo instalo ahora?"):
            print("Instálalo desde https://ollama.com/download y vuelve a abrir instalar.bat.")
            return False
        try:
            subprocess.run(["winget", "install", "-e", "--id", "Ollama.Ollama"])
        except OSError:
            print("No encontré winget. Instala Ollama desde https://ollama.com/download y vuelve a abrir instalar.bat.")
            return False
    print("Descargando el modelo. Puede tardar bastante.")
    if ia_local.descargar(modelo):
        return True
    print("No se pudo descargar. La aplicación queda sin IA; para reintentarlo, vuelve a abrir instalar.bat.")
    return False


def _acceso_directo() -> None:
    orden = (
        "$s=New-Object -ComObject WScript.Shell;"
        "$l=$s.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Asistente de facturas.lnk'));"
        "$l.TargetPath=$env:ASISTENTE_INICIO;$l.WorkingDirectory=$env:ASISTENTE_CARPETA;$l.Save()"
    )
    entorno = os.environ | {"ASISTENTE_INICIO": str(RAIZ / "iniciar.bat"), "ASISTENTE_CARPETA": str(RAIZ)}
    try:
        hecho = subprocess.run(["powershell", "-NoProfile", "-Command", orden], env=entorno).returncode == 0
    except OSError:
        hecho = False
    print("Creé un acceso directo en el escritorio." if hecho else "No pude crear el acceso directo. Abre iniciar.bat desde esta carpeta.")


def main(ruta_config: Path = RAIZ / "config.json") -> None:
    actual = cargar(ruta_config) if ruta_config.exists() else None
    carpeta = _carpeta_facturas(actual.carpeta_facturas if actual else None)
    if carpeta:
        datos = actual.carpeta_datos if actual else _carpeta_datos()
        if en_la_nube(datos):
            print(f"ATENCIÓN: la base de datos quedará en {datos}, que parece sincronizarse con internet.")
        _nombres(datos)
    modelo = Configuracion.modelo
    con_ia = _ia(modelo)
    if carpeta:
        contenido = {
            "carpeta_facturas": str(carpeta), "carpeta_datos": str(datos),
            "puerto": actual.puerto if actual else Configuracion.puerto, "modelo": modelo if con_ia else "",
        }
        ruta_config.write_text(json.dumps(contenido, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nBase de datos y copias de seguridad: {datos}")
    if sys.platform == "win32":
        _acceso_directo()
    print("\nListo. Abre la aplicación con iniciar.bat o con el acceso directo.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nInstalación cancelada. Puedes repetirla cuando quieras.")
