# Plan: Clean Architecture con puertos y adaptadores

> **Para quien lo ejecute:** usar `superpowers:executing-plans` (o `superpowers:subagent-driven-development`), paso a paso. Las casillas `- [ ]` marcan el avance.

**Objetivo:** ordenar `asistente/` en dominio, aplicación y adaptadores sin cambiar nada de lo que hace la aplicación.

**Arquitectura:** las dependencias van hacia adentro. La aplicación declara cinco puertos con `typing.Protocol`; SQLite, los lectores, Excel, Ollama y la carpeta son adaptadores de salida; FastAPI es el de entrada. `__main__.py` une las piezas.

**Con qué:** Python 3.13, FastAPI, SQLite, lxml, pdfplumber, XlsxWriter, Ollama y pytest. Sin librerías nuevas.

**Diseño:** `docs/superpowers/specs/2026-12-28-arquitectura-design.md`

## Reglas para todas las tareas

- No cambian la pantalla, la API, el esquema de la base, `config.json`, los `.bat` ni el Excel.
- `VERSION_LECTOR` sigue en 3: este cambio no debe hacer releer ningún PDF.
- En las pruebas actuales solo cambian las importaciones y dónde se sustituyen piezas, nunca lo que comprueban.
- Sin módulos de compatibilidad con los nombres antiguos.
- Solo facturas ficticias. Commits locales, sin línea de coautor. No se sube nada sin permiso.
- Cada tarea termina con todas las pruebas pasando.

## Qué va a cada sitio

| Hoy | Después |
|---|---|
| `modelo.py` | `dominio/factura.py` |
| `validacion.py` | `dominio/validacion.py` |
| `almacen.py` | `plano` a `dominio/texto.py`; `FacturaGuardada` y `Archivo` a `dominio/documento.py`; el resto a `adaptadores/salida/sqlite/repositorio.py` |
| `consultas.py` | `dominio/busqueda.py` y `aplicacion/buscar.py`; el SQL, al repositorio |
| `lector_pdf.py` | `adaptadores/salida/lectores/pdf.py`; `diferencia` a `dominio/comparacion.py` |
| `lector_xml.py`, `lector_general.py`, `tabla_pdf.py` | `adaptadores/salida/lectores/` (`xml.py`, `general.py`, `tabla.py`) |
| `procesador.py` | `aplicacion/procesar.py`; el acceso al disco, a `adaptadores/salida/carpeta.py` |
| `interprete.py` | `aplicacion/interpretar.py`; la conexión, a `adaptadores/salida/ollama/modelo.py` |
| `reglas.py`, `ortografia.py` | `aplicacion/` |
| `exportador.py` | `adaptadores/salida/excel/exportador.py` y `aplicacion/exportar.py` |
| `nombres.py`, `copias.py`, `ia_local.py` | `excel/nombres.py`, `sqlite/copias.py`, `ollama/programa.py`, en `adaptadores/salida/` |
| `servidor.py`, `web/` | `adaptadores/entrada/web/servidor.py` y `estaticos/` |

Todos los comandos se ejecutan desde la raíz del proyecto, con esta variable definida:

```bash
export TRABAJO=/private/tmp/claude-501/s/155252022252/scratchpad/arquitectura
```

---

### Tarea 1: Punto de comparación, dominio y regla de dependencias

**Archivos**
- Crear: `asistente/dominio/{texto,documento,busqueda,comparacion}.py`, `tests/test_arquitectura.py`
- Mover: `modelo.py`, `validacion.py`
- Modificar: los módulos que los importan

**Produce**
- `plano(texto) -> str`; `Archivo`, `FacturaGuardada`, `PENDIENTE`, `TIPOS`
- `Filtros`, `Total`, `Resultado`, `COLUMNAS`, `resumir(facturas, filtros) -> Resultado`, `describir(filtros, nombres) -> list[tuple[str, str]]`
- `diferencia(xml, pdf, texto) -> str | None`

- [ ] **Paso 1: Crear la rama y las herramientas temporales, fuera del repositorio**

`foto.py` guarda todo lo observable: API, Excel, pantalla y base de datos. Sirve para la versión de antes y la de después.

```bash
git switch -c arquitectura
mkdir -p "$TRABAJO"
cat > "$TRABAJO/editar.py" <<'E'
from pathlib import Path


def cambia(ruta, *pares):
    """Reemplaza textos que deben aparecer exactamente una vez."""
    p = Path(ruta)
    s = p.read_text(encoding="utf-8")
    for antes, despues in pares:
        assert s.count(antes) == 1, (ruta, s.count(antes), antes)
        s = s.replace(antes, despues)
    p.write_text(s, encoding="utf-8")


def en_todos(*pares, carpetas=("asistente", "tests", "evaluacion")):
    """Reemplaza textos, normalmente importaciones, en todo el código."""
    for carpeta in carpetas:
        for p in Path(carpeta).rglob("*.py"):
            s = nuevo = p.read_text(encoding="utf-8")
            for antes, despues in pares:
                nuevo = nuevo.replace(antes, despues)
            if nuevo != s:
                p.write_text(nuevo, encoding="utf-8")


def corta(ruta, desde, hasta=None):
    """Quita del archivo el trozo entre dos textos y lo devuelve."""
    p = Path(ruta)
    s = p.read_text(encoding="utf-8")
    i = s.index(desde)
    j = s.index(hasta, i) if hasta else len(s)
    p.write_text(s[:i] + s[j:], encoding="utf-8")
    return s[i:j].rstrip() + "\n"
E
cat > "$TRABAJO/foto.py" <<'E'
"""Uso: python foto.py CARPETA_FACTURAS CARPETA_DATOS SALIDA.json"""
import io
import json
import re
import sqlite3
import sys
import time
import zipfile
from pathlib import Path

import pdfplumber
from fastapi.testclient import TestClient

from asistente.configuracion import Configuracion
from ejemplos import generar as g

try:
    from asistente.__main__ import construir
except ImportError:
    from asistente.servidor import crear_app as construir

facturas, datos, salida = map(Path, sys.argv[1:])
if not facturas.exists():
    g.escribir(facturas)
abiertos, abrir = [], pdfplumber.open
pdfplumber.open = lambda *a, **k: abiertos.append(1) or abrir(*a, **k)
foto = {}


def excel(contenido):
    partes = zipfile.ZipFile(io.BytesIO(contenido))
    return {n: re.sub(r"\d\d/\d\d/\d{4} \d\d:\d\d", "", partes.read(n).decode()) for n in partes.namelist() if n != "docProps/core.xml"}


with TestClient(construir(Configuracion(facturas, datos, modelo="")), base_url="http://127.0.0.1:8765") as c:
    ver = lambda metodo, ruta, **k: foto.__setitem__(f"{metodo} {ruta} {k}", [(r := c.request(metodo, ruta, **k)).status_code, r.text])
    c.post("/api/procesar")
    while c.get("/api/estado").json()["proceso"]["activo"]:
        time.sleep(0.05)
    print("PDF abiertos:", len(abiertos))
    foto["estado"] = {k: v for k, v in c.get("/api/estado").json().items() if k != "proceso"}
    for ruta in ("/", "/web/app.js", "/web/estilos.css", "/api/revisar"):
        ver("GET", ruta)
    todas = c.post("/api/buscar", json={"filtros": {}}).json()["facturas"]
    for f in todas:
        r = c.get(f"/api/facturas/{f['id']}/pdf")
        foto[f"pdf {f['id']}"] = [r.status_code, len(r.content), r.headers.get("content-disposition")]
    for archivo in ("constancia-de-pago.pdf", "danado.xml", "../secreto.pdf"):
        foto[f"apartado {archivo}"] = c.get("/api/revisar/pdf", params={"archivo": archivo}).status_code
    busquedas = [
        {}, {"moneda": "USD"}, {"desde": "2026-11-01", "hasta": "2026-11-30"}, {"proveedor": "20000000004"}, {"numero": "305"},
        {"numero": "F001-0305"}, {"con_detraccion": True}, {"con_detraccion": False}, {"total_minimo": 500, "total_maximo": 1500},
        {"texto_concepto": "tóner"}, {"agrupar_por_proveedor": True},
    ]
    for filtros in busquedas:
        ver("POST", "/api/buscar", json={"filtros": filtros})
        for extra in ({}, {"pregunta": "x", "columnas": ["numero", "total", "neto"]}):
            foto[f"excel {filtros} {extra}"] = excel(c.post("/api/excel", json={"filtros": filtros, **extra}).content)
    for pregunta in ("facturas de noviembre en dólares", "total por proveedor", "facturas de andnia", "cuéntame un chiste"):
        ver("POST", "/api/interpretar", json={"pregunta": pregunta})
with sqlite3.connect(datos / "facturas.db") as db:
    foto["base"] = [*db.iterdump(), db.execute("PRAGMA user_version").fetchone()[0]]
salida.write_text(json.dumps(foto, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
print("Guardado:", len(foto), "resultados")
E
```

`pruebas.sh` ejecuta todas las pruebas en tres partes simultáneas.

```bash
cat > "$TRABAJO/pruebas.sh" <<'E'
partes=(tests/test_*.py)
for i in 0 1 2; do
  propias=()
  for n in {1..$#partes}; do (( n % 3 == i )) && propias+=($partes[n]); done
  .venv/bin/python -m pytest -q -p no:cacheprovider $propias > "$TRABAJO/parte$i.txt" 2>&1 &
done
wait
grep -hE "^(FAILED|ERROR)|passed|failed|error in" "$TRABAJO"/parte?.txt
E
```

- [ ] **Paso 2: Guardar los resultados de la versión actual**

```bash
rm -rf "$TRABAJO/facturas" "$TRABAJO/datos-antes"
PYTHONPATH=. .venv/bin/python "$TRABAJO/foto.py" "$TRABAJO/facturas" "$TRABAJO/datos-antes" "$TRABAJO/antes.json"
```

Esperado: `Guardado:` con más de 50 resultados.

- [ ] **Paso 3: Escribir la prueba de arquitectura**

```bash
cat > tests/test_arquitectura.py <<'E'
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


def test_existe_el_dominio():
    assert {p.stem for p in (PAQUETE / "dominio").glob("*.py")} >= {"factura", "documento", "busqueda", "validacion", "comparacion", "texto"}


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
E
.venv/bin/python -m pytest -q tests/test_arquitectura.py | tail -3
```

Esperado: falla solo `test_existe_el_dominio`.

- [ ] **Paso 4: Mover y separar el dominio**

```bash
mkdir -p asistente/dominio && touch asistente/dominio/__init__.py
git mv asistente/modelo.py asistente/dominio/factura.py
git mv asistente/validacion.py asistente/dominio/validacion.py
PYTHONPATH="$TRABAJO" .venv/bin/python - <<'E'
from pathlib import Path

from editar import cambia, corta, en_todos

D = Path("asistente/dominio")
cambia(D / "validacion.py", ("from .modelo import", "from .factura import"))

plano = corta("asistente/almacen.py", "def plano(", "def _centimos(")
(D / "texto.py").write_text(f'"""Comparación de textos."""\nimport unicodedata\n\n\n{plano}', encoding="utf-8")

clases = corta("asistente/almacen.py", "@dataclass(frozen=True, kw_only=True)\nclass FacturaGuardada", "class Almacen:")
(D / "documento.py").write_text(
    '"""Lo que se guarda de cada factura y de cada archivo de la carpeta."""\nfrom dataclasses import dataclass\n\n'
    "from .factura import Factura, NoEsFactura\n\n"
    'TIPOS = (".xml", ".pdf")  # en este orden: cada PDF se une a un XML ya leído\n\n\n' + clases, encoding="utf-8")

comparar = corta("asistente/lector_pdf.py", "def diferencia(")
(D / "comparacion.py").write_text(f'"""Compara un PDF con el XML de la misma factura."""\nimport re\n\nfrom .factura import Factura\n\n\n{comparar}', encoding="utf-8")
p = Path("asistente/lector_pdf.py")
p.write_text(p.read_text(encoding="utf-8").rstrip() + "\n", encoding="utf-8")

c = "asistente/consultas.py"
clases = corta(c, "@dataclass(frozen=True)\nclass Filtros", "def buscar(")
describir = corta(c, "def describir(")
grupos = corta(c, "    grupos: list[Total] = []")
cambia(c, ('    facturas = almacen.facturas(" AND ".join(condiciones), tuple(valores))',
           '    return resumir(almacen.facturas(" AND ".join(condiciones), tuple(valores)), filtros)'))
p = Path(c)
s = p.read_text(encoding="utf-8")
p.write_text(
    '"""Busca facturas y suma sus totales, siempre separados por moneda."""\nfrom .almacen import Almacen\nfrom .dominio import busqueda\n'
    "from .dominio.busqueda import Filtros, Resultado, resumir\nfrom .dominio.factura import normalizar_numero\nfrom .dominio.texto import plano\n\n\n"
    + s[s.index("def buscar("):].rstrip()
    + "\n\n\ndef describir(almacen: Almacen, filtros: Filtros) -> list[tuple[str, str]]:\n"
    '    return busqueda.describir(filtros, {p["ruc"]: p["nombre"] for p in almacen.proveedores()})\n', encoding="utf-8")
(D / "busqueda.py").write_text(
    '"""Qué se puede buscar y cómo se resume: siempre con los totales separados por moneda."""\n'
    "from collections.abc import Iterable\nfrom dataclasses import dataclass\nfrom datetime import date\nfrom decimal import Decimal\n\n"
    "from .documento import FacturaGuardada\nfrom .factura import MONEDAS\nfrom .texto import plano\n\n"
    "# Datos de una factura que se pueden elegir para el Excel, en el orden del formato completo.\nCOLUMNAS = (\n"
    '    "numero", "fecha", "nombre", "ruc", "concepto", "moneda", "importe", "igv", "total", "detraccion", "retencion", "neto",\n'
    '    "estatus", "fecha_pago", "comentarios", "receptor",\n)\n\n\n'
    + clases + "\n\ndef resumir(facturas: list[FacturaGuardada], filtros: Filtros) -> Resultado:\n" + grupos + "\n\n" + describir, encoding="utf-8")
cambia(D / "busqueda.py",
    ("def describir(almacen: Almacen, filtros: Filtros)", "def describir(filtros: Filtros, nombres: dict[str, str])"),
    ('        nombres = {p["ruc"]: p["nombre"] for p in almacen.proveedores()}\n', ""),
    ('    """Los filtros en palabras, para el Excel."""', '    """Los filtros en palabras, para el Excel. `nombres` es el de cada RUC."""'))

cambia("asistente/almacen.py",
    ("import unicodedata\n", ""), ("from dataclasses import dataclass\n", ""),
    ("from .modelo import Factura, NoEsFactura\n",
     "from .dominio.documento import PENDIENTE, Archivo, FacturaGuardada\nfrom .dominio.factura import Factura\nfrom .dominio.texto import plano\n"))
e = "asistente/exportador.py"
corta(e, "CLAVES = (", "MONTOS = {")
cambia(e, ("from .consultas import Filtros, Resultado, describir", "from .consultas import describir\nfrom .dominio.busqueda import COLUMNAS, Filtros, Resultado"),
       ("columnas or CLAVES", "columnas or COLUMNAS"), ("zip(CLAVES, CABECERAS", "zip(COLUMNAS, CABECERAS"))
cambia("asistente/procesador.py",
    ("from .almacen import PENDIENTE, Almacen, Archivo\n", "from .almacen import Almacen\nfrom .dominio.comparacion import diferencia\nfrom .dominio.documento import PENDIENTE, TIPOS, Archivo\n"),
    ("import diferencia, leer_conocido", "import leer_conocido"),
    ('TIPOS = (".xml", ".pdf")  # en este orden: cada PDF se une a un XML ya leído\n', ""))
s = Path("asistente/servidor.py")
s.write_text(s.read_text(encoding="utf-8").replace("CLAVES", "COLUMNAS"), encoding="utf-8")
cambia(s, ("from .almacen import Almacen, Archivo, FacturaGuardada\n", "from .almacen import Almacen\n"),
    ("from .consultas import Filtros, Total, buscar\nfrom .exportador import COLUMNAS, crear_excel\n",
     "from .consultas import buscar\nfrom .dominio.busqueda import COLUMNAS, Filtros, Total\nfrom .dominio.documento import Archivo, FacturaGuardada\nfrom .exportador import crear_excel\n"))
en_todos(
    ("from .almacen import plano", "from .dominio.texto import plano"), ("from .modelo import", "from .dominio.factura import"),
    ("from .validacion import", "from .dominio.validacion import"), ("from .consultas import Filtros\n", "from .dominio.busqueda import Filtros\n"),
    ("from asistente.modelo import", "from asistente.dominio.factura import"), ("from asistente.validacion import", "from asistente.dominio.validacion import"),
    ("from asistente.almacen import plano", "from asistente.dominio.texto import plano"),
    ("from asistente.consultas import Filtros\n", "from asistente.dominio.busqueda import Filtros\n"),
    ("from asistente.consultas import Filtros, ", "from asistente.dominio.busqueda import Filtros\nfrom asistente.consultas import "))
E
```

- [ ] **Paso 5: Comprobar y guardar**

```bash
zsh "$TRABAJO/pruebas.sh"
git add -A asistente tests evaluacion && git commit -q -m "refactor: separar el dominio y vigilar las dependencias"
```

Esperado: todo pasa.

---

### Tarea 2: Repositorio

**Archivos**
- Crear: `asistente/aplicacion/puertos.py`
- Mover: `almacen.py` a `adaptadores/salida/sqlite/repositorio.py`, `copias.py` a `sqlite/copias.py`, `consultas.py` a `aplicacion/buscar.py`
- Modificar: `procesador.py`, `servidor.py`, `exportador.py`, `instalar.py`, `actualizar.py`, `__main__.py`
- Prueba: `tests/test_puertos.py`

**Usa:** `Filtros`, `Resultado`, `resumir`, `describir`, `Archivo`, `FacturaGuardada`.

**Produce**
- El puerto `Repositorio` y `RepositorioSQLite(ruta: Path)`
- `buscar(repositorio, filtros) -> Resultado` y `describir(repositorio, filtros)` en `aplicacion/buscar.py`

- [ ] **Paso 1: Escribir la prueba**

```bash
cat > tests/test_puertos.py <<'E'
"""Cada adaptador ofrece las operaciones de su puerto, con los mismos parámetros."""
import inspect

import pytest

from asistente.adaptadores.salida.sqlite.repositorio import RepositorioSQLite
from asistente.aplicacion import puertos
from asistente.dominio.busqueda import Filtros
from ejemplos import generar as g
from asistente.lector_xml import leer_xml

PARES = [(puertos.Repositorio, RepositorioSQLite)]


@pytest.mark.parametrize("puerto, adaptador", PARES, ids=lambda c: c.__name__)
def test_el_adaptador_cumple_su_puerto(puerto, adaptador):
    operaciones = {n: f for n, f in vars(puerto).items() if inspect.isfunction(f) and not n.startswith("_")}
    assert operaciones
    for nombre, operacion in operaciones.items():
        assert list(inspect.signature(getattr(adaptador, nombre)).parameters) == list(inspect.signature(operacion).parameters), nombre


def test_el_repositorio_busca_con_filtros_y_por_id(almacen):
    ids = [almacen.guardar_factura(leer_xml(g.xml(f)), f"{i}.xml") for i, f in enumerate(g.VALIDAS[:3])]
    assert [f.id for f in almacen.buscar(Filtros(numero=g.VALIDAS[1].numero))] == [ids[1]]
    assert almacen.factura(ids[2]).archivo == "2.xml" and almacen.factura(999) is None
    almacen.poner_receptor(ids[0], "")
    assert [f.id for f in almacen.sin_receptor()] == [ids[0]]
E
.venv/bin/python -m pytest -q tests/test_puertos.py 2>&1 | tail -3
```

Esperado: error, porque no existe `asistente.adaptadores`.

- [ ] **Paso 2: Declarar el puerto**

```bash
mkdir -p asistente/aplicacion asistente/adaptadores/salida/sqlite
touch asistente/aplicacion/__init__.py asistente/adaptadores/__init__.py asistente/adaptadores/salida/__init__.py asistente/adaptadores/salida/sqlite/__init__.py
cat > asistente/aplicacion/puertos.py <<'E'
"""Lo que la aplicación necesita del exterior. Los adaptadores lo cumplen por su forma, sin heredar."""
from contextlib import AbstractContextManager
from typing import Protocol

from ..dominio.busqueda import Filtros
from ..dominio.documento import Archivo, FacturaGuardada
from ..dominio.factura import Factura


class Repositorio(Protocol):
    """Guarda las facturas, sus proveedores y el estado de cada archivo."""

    version_lector: int  # con qué versión del lector de PDF se procesó la carpeta por última vez

    def transaccion(self) -> AbstractContextManager[None]: ...

    # Facturas
    def facturas(self) -> list[FacturaGuardada]: ...
    def buscar(self, filtros: Filtros) -> list[FacturaGuardada]: ...
    def factura(self, factura_id: int) -> FacturaGuardada | None: ...
    def buscar_referencia(self, ruc: str, clave: str) -> FacturaGuardada | None: ...
    def sin_receptor(self) -> list[FacturaGuardada]: ...
    def guardar_factura(self, f: Factura, archivo: str) -> int: ...
    def reemplazar_factura(self, factura_id: int, f: Factura, archivo: str) -> int: ...
    def liberar_factura(self, factura_id: int) -> None: ...
    def poner_receptor(self, factura_id: int, receptor: str) -> None: ...

    # Archivos
    def archivos(self, estado: str | None = None) -> list[Archivo]: ...
    def sin_leer(self) -> list[Archivo]: ...
    def pdfs(self) -> dict[int, tuple[str, str | None]]: ...
    def guardar_archivo(self, a: Archivo) -> None: ...
    def olvidar_archivo(self, ruta: str) -> None: ...
    def volver_a_leer(self, archivo: Archivo) -> None: ...

    # Proveedores y conceptos
    def proveedores(self) -> list[dict]: ...
    def conceptos(self) -> list[str]: ...
    def poner_nombre_corto(self, ruc: str, nombre: str) -> bool: ...
E
```

- [ ] **Paso 3: Mover SQLite y llevarle todo el SQL**

```bash
git mv asistente/almacen.py asistente/adaptadores/salida/sqlite/repositorio.py
git mv asistente/copias.py asistente/adaptadores/salida/sqlite/copias.py
git mv asistente/consultas.py asistente/aplicacion/buscar.py
PYTHONPATH="$TRABAJO" .venv/bin/python - <<'E'
from pathlib import Path

from editar import cambia, corta, en_todos

R = "asistente/adaptadores/salida/sqlite/repositorio.py"
B = "asistente/aplicacion/buscar.py"
filtrar = corta(B, '    condiciones, valores = ["1"], []', "    return resumir(")
Path(B).write_text('''"""Caso de uso: buscar facturas y resumirlas."""
from ..dominio import busqueda
from ..dominio.busqueda import Filtros, Resultado
from .puertos import Repositorio


def buscar(repositorio: Repositorio, filtros: Filtros) -> Resultado:
    return busqueda.resumir(repositorio.buscar(filtros), filtros)


def describir(repositorio: Repositorio, filtros: Filtros) -> list[tuple[str, str]]:
    """Los filtros en palabras, para el Excel."""
    return busqueda.describir(filtros, {p["ruc"]: p["nombre"] for p in repositorio.proveedores()})
''', encoding="utf-8")

corta(R, "    def buscar_clave(", "    def buscar_referencia(")
corta(R, "    def cambiar_archivo_origen(", "    def archivos(")
cambia(R,
    ("from .dominio.documento import", "from ....dominio.busqueda import Filtros\nfrom ....dominio.documento import"),
    ("from .dominio.factura import Factura\n", "from ....dominio.factura import Factura, normalizar_numero\n"),
    ("from .dominio.texto", "from ....dominio.texto"),
    ("class Almacen:\n", 'class RepositorioSQLite:\n    """Adaptador del puerto Repositorio."""\n\n'),
    ('    def facturas(self, donde: str = "1", valores: tuple = ()) -> list[FacturaGuardada]:', '    def _seleccionar(self, donde: str = "1", valores: tuple = ()) -> list[FacturaGuardada]:'),
    ("    def buscar_referencia(", '''    def facturas(self) -> list[FacturaGuardada]:
        return self._seleccionar()

    def factura(self, factura_id: int) -> FacturaGuardada | None:
        return next(iter(self._seleccionar("f.id = ?", (factura_id,))), None)

    def sin_receptor(self) -> list[FacturaGuardada]:
        """Las leídas de un XML antes de existir este dato."""
        return self._seleccionar("f.origen = 'XML' AND f.receptor = ''")

    def buscar(self, filtros: Filtros) -> list[FacturaGuardada]:
''' + "".join(f"    {l}\n" if l else "\n" for l in filtrar.splitlines()) + '''        return self._seleccionar(" AND ".join(condiciones), tuple(valores))

    def buscar_referencia('''),
    ('self.facturas("f.ruc = ? AND f.clave = ?"', 'self._seleccionar("f.ruc = ? AND f.clave = ?"'))
cambia("asistente/procesador.py",
    ("self.almacen.buscar_clave(factura)", "self.almacen.buscar_referencia(factura.ruc, factura.clave)"),
    ('next(iter(self.almacen.facturas("f.id = ?", (archivo.factura_id,))))', "self.almacen.factura(archivo.factura_id)"),
    ('''almacen.facturas("f.origen = 'XML' AND f.receptor = ''"):  # guardadas antes de existir este dato''', "almacen.sin_receptor():"))
en_todos(
    ("from .almacen import Almacen\n", "from .adaptadores.salida.sqlite.repositorio import RepositorioSQLite\n"),
    ("from asistente.almacen import Almacen\n", "from asistente.adaptadores.salida.sqlite.repositorio import RepositorioSQLite\n"),
    ("from .consultas import", "from .aplicacion.buscar import"), ("from asistente.consultas import", "from asistente.aplicacion.buscar import"),
    ("from .copias import", "from .adaptadores.salida.sqlite.copias import"),
    ("from asistente.copias import", "from asistente.adaptadores.salida.sqlite.copias import"),
    ("Almacen(", "RepositorioSQLite("), (": Almacen", ": RepositorioSQLite"))
E
zsh "$TRABAJO/pruebas.sh"
```

Esperado: todo pasa.

- [ ] **Paso 4: Guardar**

```bash
git add -A asistente tests evaluacion && git commit -q -m "refactor: llevar todo el SQL al repositorio"
```

---

### Tarea 3: Lectores, carpeta y procesamiento

**Archivos**
- Crear: `adaptadores/salida/carpeta.py`, `adaptadores/salida/lectores/documentos.py`, `tests/piezas.py`, `tests/test_carpeta.py`
- Mover: los cuatro lectores a `adaptadores/salida/lectores/`, `procesador.py` a `aplicacion/procesar.py`
- Modificar: `aplicacion/puertos.py`, `servidor.py` y las pruebas que sustituyen piezas

**Usa:** `Repositorio`, `diferencia`, `motivo_revision`, `TIPOS`.

**Produce**
- Puertos `Carpeta`, `LectorDocumentos` y el dato `LecturaPdf(exacta, factura, dudas, posibles, texto)`
- `CarpetaLocal(raiz: Path)`, `LectorLocal()`
- `procesar(carpeta, lector, repositorio, progreso=None) -> Resumen`
- Para las pruebas: `tests.piezas.procesar(carpeta: Path, repositorio, progreso=None)`

- [ ] **Paso 1: Escribir las pruebas**

```bash
cat > tests/test_carpeta.py <<'E'
from pathlib import Path

from asistente.adaptadores.salida.carpeta import CarpetaLocal


def test_lista_solo_documentos_y_con_ruta_relativa(tmp_path):
    (tmp_path / "2026 ñ").mkdir()
    for nombre in ("b.pdf", "2026 ñ/A.XML", "nota.txt"):
        (tmp_path / nombre).write_bytes(b"x")
    assert sorted(CarpetaLocal(tmp_path).archivos()) == ["2026 ñ/A.XML", "b.pdf"]


def test_leer_un_archivo_que_no_se_puede_abrir(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"x")
    carpeta = CarpetaLocal(tmp_path)
    assert carpeta.leer("a.pdf") == b"x" and carpeta.leer("no-existe.pdf") is None


def test_no_ubica_nada_fuera_de_la_carpeta(tmp_path):
    dentro = tmp_path / "facturas"
    dentro.mkdir()
    (dentro / "a.pdf").write_bytes(b"x")
    (tmp_path / "secreto.pdf").write_bytes(b"x")
    carpeta = CarpetaLocal(dentro)
    assert Path(carpeta.ubicar("a.pdf")) == (dentro / "a.pdf").resolve()
    for ruta in ("../secreto.pdf", str(tmp_path / "secreto.pdf"), "no-existe.pdf", ""):
        assert carpeta.ubicar(ruta) is None, ruta


def test_carpeta_que_no_existe(tmp_path):
    carpeta = CarpetaLocal(tmp_path / "x")
    assert not carpeta.existe() and carpeta.nombre == str(tmp_path / "x")
E
PYTHONPATH="$TRABAJO" .venv/bin/python - <<'E'
from editar import cambia

cambia("tests/test_puertos.py",
    ("from asistente.adaptadores.salida.sqlite", "from asistente.adaptadores.salida.carpeta import CarpetaLocal\nfrom asistente.adaptadores.salida.lectores.documentos import LectorLocal\nfrom asistente.adaptadores.salida.sqlite"),
    ("PARES = [(puertos.Repositorio, RepositorioSQLite)]", "PARES = [\n    (puertos.Repositorio, RepositorioSQLite), (puertos.Carpeta, CarpetaLocal), (puertos.LectorDocumentos, LectorLocal),\n]"))
E
.venv/bin/python -m pytest -q tests/test_carpeta.py tests/test_puertos.py 2>&1 | tail -4
```

Esperado: error, porque no existen `carpeta` ni `lectores`.

- [ ] **Paso 2: Declarar los puertos**

```bash
PYTHONPATH="$TRABAJO" .venv/bin/python - <<'E'
from pathlib import Path

from editar import cambia

P = "asistente/aplicacion/puertos.py"
cambia(P, ("from contextlib import AbstractContextManager\n", "from contextlib import AbstractContextManager\nfrom dataclasses import dataclass\n"),
       ("import Factura\n", "import DocumentoInvalido, Factura\n"))
with Path(P).open("a", encoding="utf-8") as f:
    f.write('''

class Carpeta(Protocol):
    """Los documentos de la persona. Cada archivo se nombra por su ruta relativa, con «/»."""

    nombre: str  # como la conoce la persona, para los avisos

    def existe(self) -> bool: ...
    def archivos(self) -> list[str]: ...
    def leer(self, archivo: str) -> bytes | None:
        """None si no se puede abrir."""
    def ubicar(self, archivo: str) -> str | None:
        """Ruta completa, o None si no existe o está fuera de la carpeta."""


@dataclass(frozen=True)
class LecturaPdf:
    exacta: Factura | None  # leída con un diseño conocido
    factura: Factura | None  # la exacta o, si no hay, la del lector general
    dudas: DocumentoInvalido | None  # por qué el lector general no la pudo leer
    posibles: list[tuple[str, str]]  # RUC y clave con los que buscar su XML
    texto: str


class LectorDocumentos(Protocol):
    """Convierte documentos en facturas. Si no puede, lanza DocumentoInvalido con el motivo."""

    version: int  # aumenta al mejorar la lectura de PDF

    def leer_xml(self, datos: bytes) -> Factura: ...
    def leer_pdf(self, datos: bytes) -> LecturaPdf: ...
    def leer_conceptos(self, datos: bytes) -> tuple[str, ...]: ...
''')
E
```

- [ ] **Paso 3: Mover los lectores y crear los dos adaptadores**

```bash
L=asistente/adaptadores/salida/lectores
mkdir -p $L && touch $L/__init__.py
git mv asistente/lector_xml.py $L/xml.py
git mv asistente/lector_pdf.py $L/pdf.py
git mv asistente/lector_general.py $L/general.py
git mv asistente/tabla_pdf.py $L/tabla.py
git mv asistente/procesador.py asistente/aplicacion/procesar.py
sed -i '' -e 's/^from \.dominio\./from ....dominio./' -e 's/^from \.lector_general import/from .general import/' $L/*.py
cat > $L/documentos.py <<'E'
"""Adaptador del puerto LectorDocumentos: reúne los lectores de XML y PDF."""
from ....aplicacion.puertos import LecturaPdf
from ....dominio.factura import DocumentoInvalido, Factura
from .general import leer_general
from .pdf import leer_conocido, leer_texto, referencias
from .tabla import leer_conceptos
from .xml import leer_xml

# Aumentar al mejorar la lectura de PDF: los ya guardados se vuelven a leer una vez.
VERSION_LECTOR = 3


class LectorLocal:
    @property
    def version(self) -> int:
        return VERSION_LECTOR

    def leer_xml(self, datos: bytes) -> Factura:
        return leer_xml(datos)

    def leer_pdf(self, datos: bytes) -> LecturaPdf:
        texto = leer_texto(datos)
        exacta = factura = leer_conocido(texto)
        dudas = None
        if factura is None:
            try:
                factura = leer_general(texto)
            except DocumentoInvalido as error:
                dudas = error
        posibles = [(factura.ruc, factura.clave)] if factura else referencias(texto)
        return LecturaPdf(exacta, factura, dudas, posibles, texto)

    def leer_conceptos(self, datos: bytes) -> tuple[str, ...]:
        return leer_conceptos(datos)
E
cat > asistente/adaptadores/salida/carpeta.py <<'E'
"""Adaptador del puerto Carpeta: los documentos en el disco. Solo lee."""
from pathlib import Path

from ...dominio.documento import TIPOS


class CarpetaLocal:
    def __init__(self, raiz: Path):
        self._raiz = raiz

    @property
    def nombre(self) -> str:
        return str(self._raiz)

    def existe(self) -> bool:
        return self._raiz.is_dir()

    def archivos(self) -> list[str]:
        """En orden alfabético."""
        rutas = sorted(r for r in self._raiz.rglob("*") if r.suffix.lower() in TIPOS and r.is_file())
        return [r.relative_to(self._raiz).as_posix() for r in rutas]

    def leer(self, archivo: str) -> bytes | None:
        try:
            return (self._raiz / archivo).read_bytes()
        except OSError:
            return None

    def ubicar(self, archivo: str) -> str | None:
        raiz = self._raiz.resolve()
        ruta = (raiz / archivo).resolve()
        return str(ruta) if ruta.is_relative_to(raiz) and ruta.is_file() else None
E
```

- [ ] **Paso 4: Escribir el caso de uso con los puertos**

La lógica es la de `procesador.py`. Cambian las rutas del disco por rutas relativas, y los lectores y SQLite por sus puertos.

```bash
cat > asistente/aplicacion/procesar.py <<'E'
"""Caso de uso: leer la carpeta de facturas y actualizar lo guardado solo con lo que cambió."""
import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from posixpath import basename, splitext

from ..dominio.comparacion import diferencia
from ..dominio.documento import PENDIENTE, TIPOS, Archivo
from ..dominio.factura import DocumentoInvalido, Factura
from ..dominio.validacion import motivo_revision
from .puertos import Carpeta, LectorDocumentos, Repositorio

registro = logging.getLogger(__name__)
NO_ABIERTO = "No se pudo abrir el archivo."
INESPERADO = "Error inesperado al leerlo"
# Con el mismo archivo podrían dar otro resultado: se reintentan siempre.
PASAJEROS = (PENDIENTE, NO_ABIERTO, INESPERADO)
Progreso = Callable[[int, int, str], None]


@dataclass
class Resumen:
    nuevas: int = 0
    revisar: int = 0
    ausentes: list[str] = field(default_factory=list)  # borrados de la carpeta, con su factura conservada


def _tipo(relativa: str) -> str:
    return splitext(relativa)[1].lower()


def _nombre(relativa: str) -> str:
    """Sin carpeta ni extensión: un XML y su PDF suelen llamarse igual."""
    return splitext(basename(relativa))[0].casefold()


def _huella(datos: bytes | None) -> str:
    return hashlib.sha256(datos).hexdigest() if datos is not None else ""


@dataclass
class _Lote:
    carpeta: Carpeta
    lector: LectorDocumentos
    repositorio: Repositorio
    presentes: dict[str, str]  # ruta relativa -> huella
    # Facturas y nombres de los XML que quedaron para revisar: su PDF no debe entrar en su lugar.
    rechazadas: set = field(default_factory=set)

    def abrir(self, relativa: str) -> bytes:
        datos = self.carpeta.leer(relativa)
        if datos is None:
            raise DocumentoInvalido(f"{NO_ABIERTO} Ciérralo en otros programas y vuelve a procesar.")
        return datos

    def xml(self, relativa: str, huella: str) -> bool:
        datos = self.abrir(relativa)
        try:
            factura = self.lector.leer_xml(datos)
        except DocumentoInvalido:
            self.rechazadas.add(_nombre(relativa))
            raise
        previa = self.repositorio.buscar_referencia(factura.ruc, factura.clave)
        solo_pdf = previa is not None and previa.origen == "PDF"
        if motivo := motivo_revision(factura):
            self.rechazadas.add((factura.ruc, factura.clave))
            if solo_pdf:
                with self.repositorio.transaccion():
                    self.repositorio.liberar_factura(previa.id)
            raise DocumentoInvalido(motivo)
        if not solo_pdf:
            return self._guardar(factura, previa, relativa, huella)
        with self.repositorio.transaccion():  # llegó el XML: reemplaza lo leído del PDF
            self.repositorio.liberar_factura(previa.id)
            factura_id = self.repositorio.guardar_factura(factura, relativa)
            self.repositorio.guardar_archivo(Archivo(relativa, huella, "XML", "leido", None, factura_id))
        return False

    def pdf(self, relativa: str, huella: str) -> bool:
        datos = self.abrir(relativa)
        lectura = self.lector.leer_pdf(datos)
        factura = lectura.factura
        previas = [p for r in lectura.posibles if (p := self.repositorio.buscar_referencia(*r))]
        if previas and previas[0].origen == "XML":
            nota = diferencia(previas[0], lectura.exacta, lectura.texto)
            with self.repositorio.transaccion():
                self._soltar(relativa, previas[0].id)
                self.repositorio.guardar_archivo(Archivo(relativa, huella, "PDF", "leido", nota, previas[0].id))
            return False
        if _nombre(relativa) in self.rechazadas or self.rechazadas.intersection(lectura.posibles):
            raise DocumentoInvalido("Su XML también está para revisar. Corrígelo primero.")
        if lectura.dudas:
            raise lectura.dudas
        if motivo := motivo_revision(factura):
            raise DocumentoInvalido(motivo)
        if lectura.exacta is None and (conceptos := self.lector.leer_conceptos(datos)):
            factura = replace(factura, conceptos=conceptos)
        return self._guardar(factura, previas[0] if previas else None, relativa, huella)

    def _soltar(self, relativa: str, salvo: int | None = None) -> None:
        """Quita la factura que se había leído antes de este mismo PDF, si no es la que resulta ahora."""
        archivo = next((a for a in self.repositorio.archivos("revisar") if a.ruta == relativa and a.por_releer), None)
        if archivo and archivo.factura_id != salvo:
            anterior = self.repositorio.factura(archivo.factura_id)
            if anterior.origen == "PDF" and anterior.archivo == relativa:
                self.repositorio.liberar_factura(anterior.id)

    def _guardar(self, factura: Factura, previa, relativa: str, huella: str) -> bool:
        # Manda la lectura nueva si es del mismo archivo o si el anterior ya no está en la carpeta.
        relee = previa is not None and previa.archivo == relativa
        if previa and not relee and not previa.mismos_datos(factura):
            raise DocumentoInvalido(f"La factura {factura.numero} ya existe con datos distintos en {previa.archivo}.")
        with self.repositorio.transaccion():
            self._soltar(relativa, previa.id if previa else None)
            if previa is None:
                factura_id = self.repositorio.guardar_factura(factura, relativa)
            elif relee or previa.archivo not in self.presentes:
                factura_id = self.repositorio.reemplazar_factura(previa.id, factura, relativa)
            else:
                factura_id = previa.id
            self.repositorio.guardar_archivo(Archivo(relativa, huella, factura.origen, "leido", None, factura_id))
        return previa is None

    def procesar(self, relativa: str, huella: str) -> bool:
        """Devuelve True si agregó una factura."""
        tipo = _tipo(relativa)[1:].upper()
        try:
            return (self.xml if tipo == "XML" else self.pdf)(relativa, huella)
        except DocumentoInvalido as error:
            motivo = str(error)
        except Exception as error:  # un archivo raro no debe detener a los demás
            # Sin el mensaje original: podría contener datos de la factura.
            registro.error("Fallo al leer %s (%s)", relativa, type(error).__name__)
            motivo = f"{INESPERADO} ({type(error).__name__})."
        if motivo.startswith(PASAJEROS) and any(a.ruta == relativa and a.por_releer for a in self.repositorio.archivos("revisar")):
            return False  # se conserva lo ya leído y se reintenta la próxima vez
        with self.repositorio.transaccion():
            self._soltar(relativa)
            self.repositorio.guardar_archivo(Archivo(relativa, huella, tipo, "revisar", motivo, None))
        return False


def procesar(carpeta: Carpeta, lector: LectorDocumentos, repositorio: Repositorio, progreso: Progreso | None = None) -> Resumen:
    if not carpeta.existe():
        raise FileNotFoundError(f"No existe la carpeta {carpeta.nombre}")
    presentes = {relativa: _huella(carpeta.leer(relativa)) for relativa in carpeta.archivos()}
    conocidos = {a.ruta: a for a in repositorio.archivos()}
    facturas = {f.id: f for f in repositorio.facturas()}
    huellas = set(presentes.values())
    resumen = Resumen()
    lote = _Lote(carpeta, lector, repositorio, presentes)

    for ruta, archivo in conocidos.items():
        if ruta not in presentes:
            if archivo.tipo == "PDF" and archivo.factura_id and facturas[archivo.factura_id].origen == "XML":
                repositorio.olvidar_archivo(ruta)  # la factura sigue teniendo su XML
            elif archivo.estado == "leido" and archivo.huella not in huellas:
                resumen.ausentes.append(ruta)
        elif presentes[ruta] != archivo.huella and archivo.factura_id is not None:
            if facturas[archivo.factura_id].archivo == ruta:
                with repositorio.transaccion():
                    repositorio.liberar_factura(archivo.factura_id)

    lector_nuevo = repositorio.version_lector < lector.version
    # Un PDF apartado solo puede resolverse si cambia un archivo, llega un XML o se quita uno rechazado.
    algo_cambio = any(
        _tipo(ruta) == ".xml" if ruta not in conocidos else conocidos[ruta].huella != h for ruta, h in presentes.items()
    ) or any(a.estado == "revisar" and ruta not in presentes for ruta, a in conocidos.items())
    with repositorio.transaccion():  # se anota antes de empezar, por si se interrumpe
        for a in repositorio.archivos():
            if a.ruta in presentes and (a.tipo == "PDF" if lector_nuevo else algo_cambio and a.estado == "revisar" and not a.ajeno):
                repositorio.volver_a_leer(a)
        repositorio.version_lector = max(repositorio.version_lector, lector.version)
        for f in repositorio.sin_receptor():
            if f.archivo in presentes:
                try:
                    repositorio.poner_receptor(f.id, lector.leer_xml(lote.abrir(f.archivo)).receptor)
                except DocumentoInvalido:
                    pass  # se reintenta la próxima vez

    for archivo in repositorio.archivos("revisar"):
        if archivo.ruta not in presentes:
            repositorio.olvidar_archivo(archivo.ruta)

    def pendientes(tipo: str) -> list[tuple[str, str]]:
        # Los XML apartados se releen siempre: es rápido y hay que saber qué facturas están rechazadas.
        listos = {
            a.ruta: a.huella for a in repositorio.archivos()
            if a.estado == "leido" or (a.tipo == "PDF" and not a.motivo.startswith(PASAJEROS))
        }
        return [(ruta, h) for ruta, h in presentes.items() if _tipo(ruta) == tipo and listos.get(ruta) != h]

    xml_apartados = {a.ruta for a in repositorio.archivos("revisar") if a.tipo == "XML"}
    hechos = 0
    for tipo in TIPOS:
        if tipo == ".pdf" and xml_apartados & {a.ruta for a in repositorio.archivos("leido")}:
            with repositorio.transaccion():  # un XML que antes falló ya se leyó: puede resolver su PDF
                for a in repositorio.sin_leer():
                    if a.tipo == "PDF":
                        repositorio.volver_a_leer(a)
        # Se consulta en cada vuelta: un XML nuevo o corregido hace releer su PDF.
        faltan = pendientes(tipo)
        cantidad = hechos + len(faltan) + (len(pendientes(".pdf")) if tipo == ".xml" else 0)
        for relativa, huella in faltan:
            hechos += 1
            if progreso:
                progreso(hechos, cantidad, basename(relativa))
            resumen.nuevas += lote.procesar(relativa, huella)
    resumen.revisar = len(repositorio.sin_leer())
    return resumen
E
```

- [ ] **Paso 5: Adaptar el servidor y las pruebas**

```bash
cat > tests/piezas.py <<'E'
"""Une las piezas reales, para que las pruebas no repitan cómo se conectan."""
from pathlib import Path

from asistente.adaptadores.salida.carpeta import CarpetaLocal
from asistente.adaptadores.salida.lectores.documentos import LectorLocal
from asistente.aplicacion import procesar as caso


def procesar(carpeta: Path, repositorio, progreso=None):
    return caso.procesar(CarpetaLocal(carpeta), LectorLocal(), repositorio, progreso)
E
PYTHONPATH="$TRABAJO" .venv/bin/python - <<'E'
from editar import cambia, en_todos

S = "asistente/servidor.py"
cambia(S,
    ("from .procesador import archivos_de, procesar\n", "from .adaptadores.salida.carpeta import CarpetaLocal\nfrom .adaptadores.salida.lectores.documentos import LectorLocal\nfrom .aplicacion.procesar import procesar\n"),
    ("    candado = threading.Lock()\n", "    candado = threading.Lock()\n    carpeta, lector = CarpetaLocal(config.carpeta_facturas), LectorLocal()\n"),
    ("existe = config.carpeta_facturas.is_dir()", "existe = carpeta.existe()"),
    ("len(archivos_de(config.carpeta_facturas).keys() - conocidos)", "len(set(carpeta.archivos()) - conocidos)"),
    ('None if existe else f"No existe la carpeta {config.carpeta_facturas}"', 'None if existe else f"No existe la carpeta {carpeta.nombre}"'),
    ("procesar(config.carpeta_facturas, a, avance)", "procesar(carpeta, lector, a, avance)"),
    ('        if not config.carpeta_facturas.is_dir():\n            raise HTTPException(409, f"No existe la carpeta {config.carpeta_facturas}")',
     '        if not carpeta.existe():\n            raise HTTPException(409, f"No existe la carpeta {carpeta.nombre}")'),
    ('''        carpeta = config.carpeta_facturas.resolve()
        ruta = (carpeta / relativa).resolve() if relativa else None
        if ruta is None or not ruta.is_relative_to(carpeta) or not ruta.is_file():
''', '''        ruta = carpeta.ubicar(relativa) if relativa else None
        if ruta is None:
'''),
    ("filename=ruta.name", "filename=Path(ruta).name"))
cambia("tests/test_procesador.py",
    ('''    from asistente import procesador

    nombres, original = [], procesador._Lote.pdf
    monkeypatch.setattr(procesador._Lote, "pdf", lambda lote, ruta, *r: nombres.append(ruta.name) or original(lote, ruta, *r))
''', '''    from asistente.aplicacion import procesar as caso

    nombres, original = [], caso._Lote.pdf
    monkeypatch.setattr(caso._Lote, "pdf", lambda lote, ruta, *r: nombres.append(ruta) or original(lote, ruta, *r))
'''))
LECTORES = "asistente.adaptadores.salida.lectores"
en_todos(
    ("from asistente.procesador import procesar\n", "from tests.piezas import procesar\n"),
    ("from asistente import procesador\n", f"from {LECTORES} import documentos\n"),
    ("setattr(procesador,", "setattr(documentos,"), ("procesador.VERSION_LECTOR", "documentos.VERSION_LECTOR"), ("procesador.leer_xml", "documentos.leer_xml"),
    *((f"from asistente.{a} import", f"from {LECTORES}.{b} import") for a, b in
      (("lector_xml", "xml"), ("lector_pdf", "pdf"), ("lector_general", "general"), ("tabla_pdf", "tabla"))),
    carpetas=("tests",))
E
zsh "$TRABAJO/pruebas.sh"
```

Esperado: todo pasa.

- [ ] **Paso 6: Guardar**

```bash
git add -A asistente tests && git commit -q -m "refactor: procesar la carpeta a través de puertos"
```

---

### Tarea 4: Modelo de IA y Excel

**Archivos**
- Crear: `adaptadores/salida/ollama/modelo.py`, `aplicacion/exportar.py`
- Mover: `interprete.py` a `aplicacion/interpretar.py`, `reglas.py` y `ortografia.py` a `aplicacion/`, `ia_local.py` a `ollama/programa.py`, `exportador.py` y `nombres.py` a `adaptadores/salida/excel/`
- Modificar: `puertos.py`, `servidor.py`, `__main__.py`, `instalar.py`, `evaluacion/__main__.py`, `tests/piezas.py`

**Usa:** `buscar`, `describir`, `Repositorio`, `COLUMNAS`.

**Produce**
- Puertos `ModeloIA.completar(instrucciones, texto, esquema) -> dict` y `Exportador.crear(resultado, filtros, busqueda, columnas) -> bytes`; errores `SinIA` y `RespuestaInvalida`
- `Ollama(modelo, url)`, `ExportadorExcel()`, `Interprete(ia: ModeloIA | None)`
- `exportar(repositorio, exportador, filtros, pregunta, ahora, columnas=None) -> bytes`

- [ ] **Paso 1: Ampliar la prueba de los puertos**

```bash
PYTHONPATH="$TRABAJO" .venv/bin/python - <<'E'
from editar import cambia

cambia("tests/test_puertos.py",
    ("from asistente.adaptadores.salida.lectores.documentos", "from asistente.adaptadores.salida.excel.exportador import ExportadorExcel\nfrom asistente.adaptadores.salida.lectores.documentos"),
    ("from asistente.adaptadores.salida.sqlite", "from asistente.adaptadores.salida.ollama.modelo import Ollama\nfrom asistente.adaptadores.salida.sqlite"),
    ("(puertos.LectorDocumentos, LectorLocal),\n", "(puertos.LectorDocumentos, LectorLocal),\n    (puertos.ModeloIA, Ollama), (puertos.Exportador, ExportadorExcel),\n"))
E
cat >> tests/test_puertos.py <<'E'


def test_el_interprete_funciona_con_cualquier_modelo():
    from datetime import date

    from asistente.aplicacion.interpretar import Interprete

    class Fijo:
        def completar(self, instrucciones, texto, esquema):
            return {"texto_concepto": "mantenimiento"}

    r = Interprete(Fijo()).interpretar("lo relativo a mantenimiento", date(2026, 12, 15), [], [])
    assert r.con_ia and r.filtros == Filtros(texto_concepto="mantenimiento")
E
.venv/bin/python -m pytest -q tests/test_puertos.py 2>&1 | tail -3
```

Esperado: error, porque no existe `excel`.

- [ ] **Paso 2: Declarar los puertos y mover los archivos**

```bash
A=asistente/adaptadores/salida
mkdir -p $A/ollama $A/excel && touch $A/ollama/__init__.py $A/excel/__init__.py
git mv asistente/interprete.py asistente/aplicacion/interpretar.py
git mv asistente/reglas.py asistente/aplicacion/reglas.py
git mv asistente/ortografia.py asistente/aplicacion/ortografia.py
git mv asistente/ia_local.py $A/ollama/programa.py
git mv asistente/exportador.py $A/excel/exportador.py
git mv asistente/nombres.py $A/excel/nombres.py
sed -i '' 's/^from \.dominio\./from ..dominio./' asistente/aplicacion/{interpretar,reglas,ortografia}.py
sed -i '' 's/^from \.dominio\./from ....dominio./' $A/excel/{exportador,nombres}.py
PYTHONPATH="$TRABAJO" .venv/bin/python - <<'E'
from pathlib import Path

from editar import cambia

P = "asistente/aplicacion/puertos.py"
cambia(P, ("import Filtros\n", "import Filtros, Resultado\n"))
with Path(P).open("a", encoding="utf-8") as f:
    f.write('''

class SinIA(Exception):
    """El modelo no está disponible en este equipo."""


class RespuestaInvalida(Exception):
    """El modelo respondió algo que no se puede usar."""


class ModeloIA(Protocol):
    """Un modelo que se ejecuta en este equipo. Lanza SinIA o RespuestaInvalida."""

    def completar(self, instrucciones: str, texto: str, esquema: dict) -> dict: ...


class Exportador(Protocol):
    """Crea el archivo que se descarga."""

    def crear(self, resultado: Resultado, filtros: Filtros, busqueda: list[tuple[str, str | int]], columnas: list[str] | None) -> bytes:
        """`busqueda` explica qué se buscó. Sin `columnas` se usa el formato completo."""
''')
E
```

- [ ] **Paso 3: Separar la conexión con Ollama**

```bash
cat > asistente/adaptadores/salida/ollama/modelo.py <<'E'
"""Adaptador del puerto ModeloIA: un modelo de Ollama en este equipo."""
import json
import urllib.request

from ....aplicacion.puertos import RespuestaInvalida, SinIA

OLLAMA = "http://127.0.0.1:11434"
ESPERA = 90  # segundos; la primera pregunta incluye cargar el modelo


class Ollama:
    def __init__(self, modelo: str, url: str = OLLAMA):
        if modelo.endswith("cloud"):
            raise ValueError("Ese modelo se ejecuta en la nube. Usa uno descargado, para que los datos no salgan del equipo.")
        self.modelo = modelo
        self.url = url
        # Sin proxy: la petición nunca debe pasar por otro equipo.
        self._red = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def completar(self, instrucciones: str, texto: str, esquema: dict) -> dict:
        cuerpo = {
            "model": self.modelo, "stream": False, "keep_alive": "30m", "format": esquema,
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 300},
            "messages": [{"role": "system", "content": instrucciones}, {"role": "user", "content": texto}],
        }
        peticion = urllib.request.Request(
            f"{self.url}/api/chat", json.dumps(cuerpo).encode(), {"Content-Type": "application/json"}
        )
        try:
            with self._red.open(peticion, timeout=ESPERA) as r:
                contenido = json.load(r)["message"]["content"]
        except (OSError, ValueError, KeyError) as error:
            raise SinIA(type(error).__name__) from None
        try:
            datos = json.loads(contenido)
        except ValueError:
            raise RespuestaInvalida("no es JSON") from None
        if not isinstance(datos, dict):
            raise RespuestaInvalida("no es un objeto")
        return datos
E
PYTHONPATH="$TRABAJO" .venv/bin/python - <<'E'
from editar import cambia, corta

I = "asistente/aplicacion/interpretar.py"
corta(I, "class SinIA(", "def _esquema(")
corta(I, "    def __init__(self, modelo", "    @staticmethod\n    def _validar(")
cambia(I,
    ('"""Convierte una pregunta en filtros: primero con reglas y, si no bastan, con un modelo local de Ollama."""', '"""Caso de uso: convertir una pregunta en filtros, primero con reglas y, si no bastan, con un modelo local."""'),
    ("import json\n", ""), ("import urllib.request\n", ""),
    ('OLLAMA = "http://127.0.0.1:11434"\nESPERA = 90  # segundos; la primera pregunta incluye cargar el modelo\n', ""),
    ("from .reglas import", "from .puertos import ModeloIA, RespuestaInvalida, SinIA\nfrom .reglas import"),
    ("class Interprete:\n", "class Interprete:\n    def __init__(self, ia: ModeloIA | None = None):\n        self.ia = ia\n\n"),
    ("if not self.modelo:", "if self.ia is None:"),
    ("            datos = self._preguntar(r.texto, hoy, list(rucs))\n",
     '            instrucciones = INSTRUCCIONES.format(hoy=hoy.isoformat(), proveedores="; ".join(rucs) or "ninguno")\n'
     "            datos = self.ia.completar(instrucciones, r.texto, _esquema(list(rucs)))\n"))
E
```

- [ ] **Paso 4: Separar el Excel del repositorio**

```bash
cat > asistente/aplicacion/exportar.py <<'E'
"""Caso de uso: buscar facturas y entregarlas en un archivo."""
from datetime import datetime

from ..dominio.busqueda import Filtros
from .buscar import buscar, describir
from .puertos import Exportador, Repositorio


def exportar(
    repositorio: Repositorio, exportador: Exportador, filtros: Filtros, pregunta: str, ahora: datetime, columnas: list[str] | None = None
) -> bytes:
    resultado = buscar(repositorio, filtros)
    busqueda = [
        ("Pregunta", pregunta or "(sin texto: se usaron los menús)"),
        *describir(repositorio, filtros),
        ("Facturas encontradas", len(resultado.facturas)),
        ("Documentos para revisar, no incluidos", len(repositorio.sin_leer())),
        ("Creado el", ahora.strftime("%d/%m/%Y %H:%M")),
    ]
    # La hoja de totales por proveedor suma columnas del formato completo.
    return exportador.crear(resultado, filtros, busqueda, None if filtros.agrupar_por_proveedor else columnas)
E
PYTHONPATH="$TRABAJO" .venv/bin/python - <<'E'
from pathlib import Path

from editar import cambia, corta, en_todos

X = "asistente/adaptadores/salida/excel/exportador.py"
corta(X, "    datos = [\n", "    f_izquierda =")
cambia(X,
    ('"""Crea el Excel', '"""Adaptador del puerto Exportador: crea el Excel'),
    ("from .adaptadores.salida.sqlite.repositorio import RepositorioSQLite\nfrom .aplicacion.buscar import describir\n", ""),
    ("def crear_excel(almacen: RepositorioSQLite, resultado: Resultado, filtros: Filtros, pregunta: str, columnas: list[str] | None = None) -> bytes:",
     "def _crear(resultado: Resultado, filtros: Filtros, busqueda: list[tuple[str, str | int]], columnas: list[str] | None) -> bytes:"),
    ("enumerate(datos):", "enumerate(busqueda):"))
p = Path(X)
p.write_text(p.read_text(encoding="utf-8").rstrip() + '''


class ExportadorExcel:
    def crear(self, resultado: Resultado, filtros: Filtros, busqueda: list[tuple[str, str | int]], columnas: list[str] | None) -> bytes:
        return _crear(resultado, filtros, busqueda, columnas)
''', encoding="utf-8")

cambia("asistente/servidor.py",
    ("from .exportador import crear_excel\n", "from .adaptadores.salida.excel.exportador import ExportadorExcel\nfrom .aplicacion.exportar import exportar\n"),
    ("from .interprete import Interprete\n", "from .adaptadores.salida.ollama.modelo import Ollama\nfrom .aplicacion.interpretar import Interprete\n"),
    ("    interprete = Interprete(config.modelo)\n", "    interprete = Interprete(Ollama(config.modelo) if config.modelo else None)\n    exportador = ExportadorExcel()\n"),
    ('''        filtros = b.filtros.filtros()
        with almacen() as a:
            contenido = crear_excel(a, buscar(a, filtros), filtros, b.pregunta, None if filtros.agrupar_por_proveedor else b.columnas)
        nombre = f"facturas-{datetime.now():%Y-%m-%d-%H%M%S}.xlsx"
''', '''        ahora = datetime.now()
        with almacen() as a:
            contenido = exportar(a, exportador, b.filtros.filtros(), b.pregunta, ahora, b.columnas)
        nombre = f"facturas-{ahora:%Y-%m-%d-%H%M%S}.xlsx"
'''))
cambia("asistente/__main__.py", ("from .ia_local import encender", "from .adaptadores.salida.ollama.programa import encender"))
cambia("asistente/instalar.py", ("from . import ia_local\n", "from .adaptadores.salida.ollama import programa as ia_local\n"),
       ("from .nombres import", "from .adaptadores.salida.excel.nombres import"))
cambia("evaluacion/__main__.py",
    ("from asistente.interprete import Interprete\n", "from asistente.adaptadores.salida.ollama.modelo import Ollama\nfrom asistente.aplicacion.interpretar import Interprete\n"),
    ("Interprete(modelo)", "Interprete(Ollama(modelo))"))

cambia("tests/piezas.py",
    ("from pathlib import Path\n", "from datetime import datetime\nfrom pathlib import Path\n"),
    ("from asistente.adaptadores.salida.lectores", "from asistente.adaptadores.salida.excel.exportador import ExportadorExcel\nfrom asistente.adaptadores.salida.lectores"),
    ("from asistente.aplicacion import procesar as caso\n",
     "from asistente.adaptadores.salida.ollama.modelo import OLLAMA, Ollama\nfrom asistente.aplicacion import procesar as caso\n"
     "from asistente.aplicacion.exportar import exportar\nfrom asistente.aplicacion.interpretar import Interprete\n"))
with Path("tests/piezas.py").open("a", encoding="utf-8") as f:
    f.write('''

def crear_excel(repositorio, filtros, pregunta, columnas=None) -> bytes:
    return exportar(repositorio, ExportadorExcel(), filtros, pregunta, datetime.now(), columnas)


def interprete(modelo: str, url: str = OLLAMA) -> Interprete:
    return Interprete(Ollama(modelo, url) if modelo else None)
''')
T = Path("tests/test_interprete.py")
T.write_text(T.read_text(encoding="utf-8").replace("from asistente.interprete import Interprete\n", "from tests.piezas import interprete\n").replace("Interprete(", "interprete("), encoding="utf-8")
en_todos(
    ("from asistente.exportador import CABECERAS, crear_excel\n", "from asistente.adaptadores.salida.excel.exportador import CABECERAS\n"),
    ("crear_excel(almacen, buscar(almacen, filtros), filtros,", "crear_excel(almacen, filtros,"),
    ("from asistente.reglas import", "from asistente.aplicacion.reglas import"),
    ("from asistente.nombres import", "from asistente.adaptadores.salida.excel.nombres import"),
    ("from asistente import actualizar, ia_local, instalar\n", "from asistente import actualizar, instalar\nfrom asistente.adaptadores.salida.ollama import programa as ia_local\n"),
    carpetas=("tests",))
cambia("tests/test_exportador.py", ("from tests.piezas import procesar\n", "from tests.piezas import crear_excel, procesar\n"))
E
zsh "$TRABAJO/pruebas.sh"
.venv/bin/python -c "import evaluacion.__main__"
```

Esperado: todo pasa y la evaluación se puede importar.

- [ ] **Paso 5: Guardar**

```bash
git add -A asistente tests evaluacion && git commit -q -m "refactor: separar la IA y el Excel con sus puertos"
```

---

### Tarea 5: Web y arranque

Los archivos de la pantalla van en `estaticos/`, separados de `servidor.py`: el servidor publica esa carpeta entera y no debe publicar su propio código.

**Archivos**
- Mover: `servidor.py` a `adaptadores/entrada/web/servidor.py`, `web/*` a `adaptadores/entrada/web/estaticos/`
- Modificar: `__main__.py`, `tests/test_servidor.py`, `tests/test_arquitectura.py`, los dos documentos de diseño

**Usa:** los cinco puertos y sus adaptadores.

**Produce**
- `crear_app(*, abrir, carpeta, lector, interprete, exportador, puerto, demo) -> FastAPI`
- `construir(config: Configuracion) -> FastAPI` en `__main__.py`

- [ ] **Paso 1: Escribir las pruebas**

```bash
PYTHONPATH="$TRABAJO" .venv/bin/python - <<'E'
from pathlib import Path

from editar import cambia

cambia("tests/test_arquitectura.py", ('''def test_existe_el_dominio():
    assert {p.stem for p in (PAQUETE / "dominio").glob("*.py")} >= {"factura", "documento", "busqueda", "validacion", "comparacion", "texto"}
''', '''def test_fuera_de_las_capas_solo_queda_el_arranque():
    assert {p.stem for p in PAQUETE.glob("*.py")} == {"__init__", "__main__", "instalar", "actualizar", "configuracion"}
    assert {p.name for p in PAQUETE.iterdir() if p.is_dir() and any(p.rglob("*.py"))} == {"dominio", "aplicacion", "adaptadores"}
'''))
cambia("tests/test_servidor.py", ("from asistente.servidor import crear_app\n", "from asistente.__main__ import construir\n"))
T = Path("tests/test_servidor.py")
T.write_text(T.read_text(encoding="utf-8").replace("crear_app(", "construir("), encoding="utf-8")
E
cat >> tests/test_servidor.py <<'E'


def test_no_publica_su_propio_codigo(cliente):
    assert cliente.get("/web/app.js").status_code == 200
    assert cliente.get("/web/servidor.py").status_code == 404
E
.venv/bin/python -m pytest -q tests/test_arquitectura.py tests/test_servidor.py 2>&1 | tail -4
```

Esperado: falla la prueba del arranque y no se puede importar `construir`.

- [ ] **Paso 2: Mover el servidor y conectar las piezas en `__main__`**

```bash
W=asistente/adaptadores/entrada/web
mkdir -p $W/estaticos && touch asistente/adaptadores/entrada/__init__.py $W/__init__.py
git mv asistente/web/index.html asistente/web/app.js asistente/web/estilos.css $W/estaticos/
git mv asistente/servidor.py $W/servidor.py
PYTHONPATH="$TRABAJO" .venv/bin/python - <<'E'
from pathlib import Path

from editar import cambia

S = Path("asistente/adaptadores/entrada/web/servidor.py")
s = S.read_text(encoding="utf-8")
i = s.index("from .adaptadores") if s.index("from .adaptadores") < s.index("from .configuracion") else s.index("from .configuracion")
j = s.index("registro = logging")
s = s[:i] + '''from ....aplicacion.buscar import buscar
from ....aplicacion.exportar import exportar
from ....aplicacion.interpretar import Interprete
from ....aplicacion.procesar import procesar
from ....aplicacion.puertos import Carpeta, Exportador, LectorDocumentos, Repositorio
from ....dominio.busqueda import COLUMNAS, Filtros, Total
from ....dominio.documento import Archivo, FacturaGuardada

''' + s[j:]
S.write_text(s.replace("with almacen() as a", "with abrir() as a"), encoding="utf-8")
inicio, fin = s.index("def crear_app("), s.index('    @app.middleware("http")')
cambia(S,
    ('"""Servidor local: une la base de datos, las consultas y la pantalla. Solo atiende a este equipo."""', '"""Adaptador de entrada: la pantalla y su API. Solo atiende a este equipo."""'),
    ("from contextlib import contextmanager\n", "from collections.abc import Callable\nfrom contextlib import AbstractContextManager\n"),
    ('WEB = Path(__file__).parent / "web"', 'WEB = Path(__file__).parent / "estaticos"'),
    ("def _por_revisar(a: RepositorioSQLite)", "def _por_revisar(a: Repositorio)"),
    (s[inicio:fin].replace("with almacen() as a", "with abrir() as a"), '''def crear_app(
    *,
    abrir: Callable[[], AbstractContextManager[Repositorio]],  # una conexión por petición
    carpeta: Carpeta,
    lector: LectorDocumentos,
    interprete: Interprete,
    exportador: Exportador,
    puerto: int,
    demo: bool,
) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    proceso = Proceso()
    candado = threading.Lock()
    permitidos = {f"127.0.0.1:{puerto}", f"localhost:{puerto}"}

'''),
    ('"demo": config.demo', '"demo": demo'))

M = "asistente/__main__.py"
s = Path(M).read_text(encoding="utf-8")
i, j = s.index("from .configuracion"), s.index("def _ya_abierta(")
Path(M).write_text(s[:i] + '''from .adaptadores.entrada.web.servidor import crear_app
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


''' + s[j:], encoding="utf-8")
cambia(M, ("import webbrowser\n", "import webbrowser\nfrom contextlib import contextmanager\n"),
       ("import uvicorn\n", "import uvicorn\nfrom fastapi import FastAPI\n"), ("uvicorn.run(crear_app(config)", "uvicorn.run(construir(config)"))
E
zsh "$TRABAJO/pruebas.sh"
grep -rnE "\bconfig\b|configuracion" asistente/adaptadores/entrada --include="*.py" || echo "el servidor ya no conoce la configuración"
```

Esperado: todo pasa.

- [ ] **Paso 3: Comparar con la versión anterior**

Primero desde cero y después sobre una copia de la base creada por la versión anterior.

```bash
rm -rf "$TRABAJO/datos-despues" "$TRABAJO/datos-heredados"
cp -R "$TRABAJO/datos-antes" "$TRABAJO/datos-heredados"
PYTHONPATH=. .venv/bin/python "$TRABAJO/foto.py" "$TRABAJO/facturas" "$TRABAJO/datos-despues" "$TRABAJO/despues.json"
PYTHONPATH=. .venv/bin/python "$TRABAJO/foto.py" "$TRABAJO/facturas" "$TRABAJO/datos-heredados" "$TRABAJO/heredados.json"
cmp "$TRABAJO/antes.json" "$TRABAJO/despues.json" && cmp "$TRABAJO/antes.json" "$TRABAJO/heredados.json" && echo IGUALES
```

Esperado: `IGUALES`, y la segunda ejecución muestra `PDF abiertos: 0`.

- [ ] **Paso 4: Actualizar los documentos y guardar**

```bash
PYTHONPATH="$TRABAJO" .venv/bin/python - <<'E'
from pathlib import Path

from editar import cambia

cambia("docs/superpowers/specs/2026-12-28-arquitectura-design.md",
    ("    entrada/web/        servidor.py, index.html, app.js, estilos.css", "    entrada/web/        servidor.py y estaticos/ (index.html, app.js, estilos.css)"))
p = Path("docs/superpowers/specs/2026-12-25-asistente-facturas-design.md")
s = p.read_text(encoding="utf-8")
i = s.index("\n## ")
p.write_text(s[:i].rstrip() + "\n\n> Desde el 2026-12-28 el código se ordena según `2026-12-28-arquitectura-design.md`. Los nombres de módulos de este documento son los de la fase 1.\n" + s[i:], encoding="utf-8")
E
git add -A asistente tests docs && git commit -q -m "refactor: conectar las piezas en el arranque"
git status --short
```

- [ ] **Paso 5: Probar la aplicación real y ensayar la actualización**

El ensayo parte de la versión publicada, como la laptop, y descarga la nueva desde esta carpeta. No se sube nada.

```bash
rm -rf "$TRABAJO/laptop"
git clone -q --branch main . "$TRABAJO/laptop"
git -C "$TRABAJO/laptop" reset -q --hard origin/main
RAIZ="$PWD"
echo '{"carpeta_facturas": "'"$TRABAJO"'/facturas", "carpeta_datos": "'"$TRABAJO"'/datos-heredados", "puerto": 8798, "modelo": ""}' > "$TRABAJO/laptop/config.json"
(cd "$TRABAJO/laptop" && git pull -q --ff-only origin arquitectura && "$RAIZ/.venv/bin/python" -m asistente.actualizar | tail -1
 "$RAIZ/.venv/bin/python" -m asistente --sin-navegador > /dev/null 2>&1 & P=$!
 for i in $(seq 20); do curl -sf http://127.0.0.1:8798/api/estado > /dev/null && break; sleep 0.5; done
 curl -s http://127.0.0.1:8798/api/estado | head -c 80; echo
 curl -s -o /dev/null -w "pantalla %{http_code}\n" http://127.0.0.1:8798/web/app.js
 kill $P; git status --short)
```

Esperado: `Ya tenías la última versión.`, el estado con 14 facturas, `pantalla 200` y ningún cambio pendiente (`config.json` está excluido).

- [ ] **Paso 6: Mostrar el resultado**

Contar qué se movió, los resultados de las pruebas y de la comparación. **Pedir permiso antes de unir la rama a `main` y subirla.** Queda por confirmar en Windows que los tres `.bat` funcionan.

## Si algo sale mal

`main` no se toca hasta el final. Para abandonar: `git switch main`. La base de datos no cambia de formato, así que volver a la versión anterior no requiere nada más.
