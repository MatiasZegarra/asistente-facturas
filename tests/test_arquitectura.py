"""Las dependencias van hacia adentro. Diseño: docs/superpowers/specs/2026-12-28-arquitectura-design.md"""
import ast
import sys
from pathlib import Path

import pytest

PAQUETE = Path(__file__).resolve().parent.parent / "asistente"
# Módulos propios que puede importar cada capa. Un adaptador puede usar, además, los de su carpeta.
PERMITIDO = {
    "dominio": ("asistente.dominio",),
    "aplicacion": ("asistente.dominio", "asistente.aplicacion"),
    "adaptadores/entrada": ("asistente.dominio", "asistente.aplicacion"),
    "adaptadores/salida": ("asistente.dominio", "asistente.aplicacion.puertos"),
}
# De la biblioteca estándar, lo que habla con el exterior.
EXTERIOR = {"sqlite3", "urllib", "http", "socket", "subprocess", "pathlib", "os", "shutil", "tempfile", "io"}


def importados(archivo: Path, codigo: str):
    """Nombre completo de todo lo que importa un archivo."""
    paquete = archivo.parent.relative_to(PAQUETE.parent).parts
    for nodo in ast.walk(ast.parse(codigo)):
        if isinstance(nodo, ast.Import):
            yield from (a.name for a in nodo.names)
        elif isinstance(nodo, ast.ImportFrom):
            base = [*paquete[: len(paquete) - nodo.level + 1]] if nodo.level else []
            yield from (".".join([*base, *filter(None, [nodo.module]), a.name]) for a in nodo.names)


def infracciones(archivo: Path, codigo: str) -> list[str]:
    relativa = archivo.relative_to(PAQUETE)
    capa = next((c for c in PERMITIDO if relativa.as_posix().startswith(f"{c}/")), None)
    if capa is None:
        return []  # arranque: une todas las piezas
    propios = PERMITIDO[capa]
    if capa.startswith("adaptadores/") and len(relativa.parts) > 3:
        propios += (".".join(("asistente", *relativa.parts[:3])),)

    def prohibido(modulo: str) -> bool:
        raiz = modulo.partition(".")[0]
        if raiz == "asistente":
            return not any(modulo == p or modulo.startswith(f"{p}.") for p in propios)
        return capa in ("dominio", "aplicacion") and (raiz not in sys.stdlib_module_names or raiz in EXTERIOR)

    return [m for m in importados(archivo, codigo) if prohibido(m)]


def test_cada_capa_solo_depende_hacia_adentro():
    malas = {
        p.relative_to(PAQUETE).as_posix(): i for p in PAQUETE.rglob("*.py") if (i := infracciones(p, p.read_text(encoding="utf-8")))
    }
    assert malas == {}


def test_fuera_de_las_capas_solo_queda_el_arranque():
    assert {p.stem for p in PAQUETE.glob("*.py")} == {"__init__", "__main__", "instalar", "actualizar", "configuracion"}
    assert {p.name for p in PAQUETE.iterdir() if p.is_dir() and any(p.rglob("*.py"))} == {"dominio", "aplicacion", "adaptadores"}


@pytest.mark.parametrize(
    "archivo, codigo",
    [
        ("dominio/x.py", "import sqlite3"),
        ("dominio/x.py", "from ..aplicacion.puertos import Carpeta"),
        ("aplicacion/x.py", "import pdfplumber"),
        ("aplicacion/x.py", "from pathlib import Path"),
        ("aplicacion/x.py", "def f():\n    from ..adaptadores.salida.carpeta import CarpetaLocal"),
        ("adaptadores/entrada/web/x.py", "from ...salida.sqlite.repositorio import RepositorioSQLite"),
        ("adaptadores/entrada/web/x.py", "from ....configuracion import cargar"),
        ("adaptadores/salida/excel/x.py", "from ..sqlite import repositorio"),
        ("adaptadores/salida/excel/x.py", "from ....aplicacion.buscar import buscar"),
        ("adaptadores/salida/carpeta.py", "from .sqlite import repositorio"),
    ],
)
def test_detecta_dependencias_prohibidas(archivo, codigo):
    assert infracciones(PAQUETE / archivo, codigo)


@pytest.mark.parametrize(
    "archivo, codigo",
    [
        ("aplicacion/x.py", "from ..dominio.factura import Factura\nimport re"),
        ("adaptadores/salida/lectores/x.py", "from .xml import leer_xml\nfrom ....aplicacion.puertos import LecturaPdf\nimport pdfplumber"),
        ("adaptadores/entrada/web/x.py", "from ....aplicacion.buscar import buscar\nimport fastapi"),
        ("__main__.py", "from .adaptadores.salida.carpeta import CarpetaLocal"),
    ],
)
def test_admite_las_dependencias_correctas(archivo, codigo):
    assert infracciones(PAQUETE / archivo, codigo) == []
