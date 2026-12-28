"""Lo que usan los .bat. Los .bat en sí solo se pueden ejecutar en Windows."""
import json
import re
import shutil
import sqlite3
import subprocess
from datetime import datetime

import openpyxl
import pytest

from asistente import actualizar, instalar
from asistente.adaptadores.salida.ollama import programa as ia_local
from asistente.adaptadores.salida.sqlite.repositorio import RepositorioSQLite
from asistente.configuracion import RAIZ, Configuracion, cargar
from asistente.adaptadores.salida.sqlite.copias import CONSERVAR, copia_diaria
from asistente.adaptadores.salida.excel.nombres import leer_nombres
from tests.piezas import procesar
from ejemplos import generar as g

BATS = sorted(RAIZ.glob("*.bat"))


@pytest.mark.parametrize("bat", BATS, ids=lambda b: b.name)
def test_bat_bien_formado(bat):
    datos = bat.read_bytes()
    assert datos.isascii() and datos.count(b"\n") == datos.count(b"\r\n")
    texto = datos.decode()
    etiquetas = set(re.findall(r"^:(\w+)", texto, re.MULTILINE))
    assert set(re.findall(r"goto (\w+)", texto)) == etiquetas
    for modulo in re.findall(r"-m (asistente[\w.]*)", texto):
        assert (RAIZ / (modulo.replace(".", "/") + ".py")).exists() or (RAIZ / modulo / "__main__.py").exists()
    assert "git push" not in texto


def test_estan_los_tres():
    assert [b.name for b in BATS] == ["actualizar.bat", "iniciar.bat", "instalar.bat"]


# Copias
def test_copia_una_vez_al_dia_y_conserva_las_ultimas(tmp_path):
    assert copia_diaria(tmp_path) is None  # aún no hay base de datos
    a = RepositorioSQLite(tmp_path / "facturas.db")
    a.nombres_iniciales({"20000000001": "Andina"})
    primera = copia_diaria(tmp_path, datetime(2026, 11, 1))
    with sqlite3.connect(primera) as db:
        assert db.execute("SELECT nombre_corto FROM proveedores").fetchone() == ("Andina",)
    assert copia_diaria(tmp_path, datetime(2026, 11, 1, 23)) is None
    ajeno = tmp_path / "copias" / "mi-archivo.db"
    ajeno.write_text("no tocar")
    for dia in range(2, 21):
        copia_diaria(tmp_path, datetime(2026, 11, dia))
    a.cerrar()
    copias = sorted(p.name for p in (tmp_path / "copias").glob("facturas-*"))
    assert len(copias) == CONSERVAR and copias[-1] == "facturas-2026-11-20.db" and ajeno.exists()


def test_no_copia_una_base_danada(tmp_path):
    (tmp_path / "facturas.db").write_bytes(b"esto no es una base" * 100)
    with pytest.raises(sqlite3.DatabaseError):
        copia_diaria(tmp_path)
    assert not list((tmp_path / "copias").glob("*.db"))


# Nombres cortos
def excel(ruta, filas):
    libro = openpyxl.Workbook()
    for _ in range(4):
        libro.active.append([])
    for f in filas:
        libro.active.append(f)
    libro.save(ruta)
    return ruta


def test_nombres_del_excel(tmp_path):
    ruta = excel(tmp_path / "a.xlsx", [
        ["Reporte"], [None, "NRO.", "RAZÓN  SOCIAL", " RUC "],
        [None, "F1", "ANDINA", 20000000001], [None, "F2", "Andina Redes", "20000000001"], [None, "F3", "Andina Redes ", 20000000001.0],
        [None, "F4", "Sin RUC", None], [None, "F5", "Malo", 123], [None, "F6", "Luz", 20000000005], [],
    ])
    assert leer_nombres(ruta) == {"20000000001": "Andina Redes", "20000000005": "Luz"}
    assert leer_nombres(excel(tmp_path / "b.xlsx", [["otra", "cosa"]])) == {}


@pytest.mark.parametrize("tipo", ["xml", "pdf"])
def test_nombres_antes_de_tener_facturas(almacen, carpeta, tipo):
    assert almacen.nombres_iniciales({"20000000001": "Andina", "20000000009": "Nadie"}) == 2
    assert almacen.nombres_iniciales({"20000000001": "Otro"}) == 0
    assert almacen.proveedores() == []
    f = g.VALIDAS[0]
    (carpeta / "a.xml").write_bytes(g.xml(f)) if tipo == "xml" else g.pdf(f, carpeta / "a.pdf")
    procesar(carpeta, almacen)
    (guardada,) = almacen.facturas()
    assert guardada.nombre == "Andina" and guardada.razon_legal == g.PROVEEDORES["redes"][1]


# Instalador
@pytest.fixture
def responder(monkeypatch, tmp_path):
    for v in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial", "LOCALAPPDATA"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(instalar, "RAIZ", tmp_path / "asistente-facturas")

    def con(*respuestas):
        pendientes = list(respuestas)
        monkeypatch.setattr("builtins.input", lambda *_: pendientes.pop(0))
        return pendientes

    return con


def test_instalar_guarda_la_configuracion_y_se_puede_repetir(responder, tmp_path):
    facturas = tmp_path / "Mis facturas ñ"
    facturas.mkdir()
    libro = excel(tmp_path / "n.xlsx", [["RUC", "RAZÓN SOCIAL"], [20000000001, "Andina"]])
    config = tmp_path / "config.json"
    quedan = responder(str(tmp_path / "no existe"), f'"{facturas}"', f'"{libro}"', "quizá", "n")
    instalar.main(config)
    c = cargar(config)
    assert quedan == [] and c.carpeta_facturas == facturas.resolve() and c.modelo == ""
    assert c.carpeta_datos == tmp_path / "asistente-facturas-datos" and (c.carpeta_datos / "facturas.db").exists()
    antes = config.read_text(encoding="utf-8")
    responder("", "", "n")
    instalar.main(config)
    assert config.read_text(encoding="utf-8") == antes


def test_instalar_en_demostracion_no_crea_configuracion(responder, tmp_path):
    responder("", "n")
    instalar.main(tmp_path / "config.json")
    assert not (tmp_path / "config.json").exists()


def test_avisa_si_la_carpeta_esta_en_la_nube(responder, tmp_path, monkeypatch):
    nube, normal, raro = tmp_path / "OneDrive - Empresa" / "Facturas", tmp_path / "Facturas", tmp_path / "Sincronizada"
    for c in (nube, normal, raro):
        c.mkdir(parents=True)
    monkeypatch.setenv("OneDrive", str(raro))
    assert instalar.en_la_nube(nube) and instalar.en_la_nube(raro / "x") and not instalar.en_la_nube(normal)
    responder(str(nube), "n", str(normal), "", "n")
    instalar.main(tmp_path / "config.json")
    assert cargar(tmp_path / "config.json").carpeta_facturas == normal.resolve()


def test_instalar_con_ia(responder, tmp_path, monkeypatch):
    (tmp_path / "f").mkdir()
    monkeypatch.setattr(ia_local, "programa", lambda: "ollama")
    for descargo, modelo in ((True, Configuracion.modelo), (False, "")):
        monkeypatch.setattr(ia_local, "descargar", lambda m, d=descargo: d)
        responder(str(tmp_path / "f"), "", "s")
        instalar.main(tmp_path / "config.json")
        assert cargar(tmp_path / "config.json").modelo == modelo


# Actualizar: repositorio de verdad, con un "GitHub" en otra carpeta
def test_actualizar(tmp_path, monkeypatch, capsys):
    def git(donde, *orden):
        subprocess.run(["git", "-C", str(donde), "-c", "user.name=x", "-c", "user.email=x@x", *orden], check=True, capture_output=True)

    origen, laptop = tmp_path / "origen", tmp_path / "laptop"
    origen.mkdir()
    git(origen, "init", "-b", "main")
    (origen / "requirements.txt").write_text("a==1\n")
    git(origen, "add", ".")
    git(origen, "commit", "-m", "1")
    subprocess.run(["git", "clone", str(origen), str(laptop)], check=True, capture_output=True)
    datos = tmp_path / "datos"
    datos.mkdir()
    RepositorioSQLite(datos / "facturas.db").cerrar()
    instalaciones, ejecutar = [], subprocess.run

    def falso(orden, **k):
        if "pip" in orden:
            instalaciones.append(orden)
            return subprocess.CompletedProcess(orden, 0)
        return ejecutar(orden, **k)

    monkeypatch.setattr(actualizar, "RAIZ", laptop)
    monkeypatch.setattr(actualizar, "cargar", lambda: Configuracion(tmp_path, datos, puerto=59999))
    monkeypatch.setattr(actualizar.subprocess, "run", falso)

    actualizar.main()
    assert "última versión" in capsys.readouterr().out and not instalaciones
    assert len(list((datos / "copias").glob("*.db"))) == 1

    (origen / "requirements.txt").write_text("a==2\n")
    git(origen, "commit", "-am", "2")
    actualizar.main()
    assert "terminada" in capsys.readouterr().out and len(instalaciones) == 1 and (laptop / "requirements.txt").read_text() == "a==2\n"

    shutil.rmtree(origen)
    with pytest.raises(SystemExit, match="Todo sigue como estaba"):
        actualizar.main()


def test_encender_no_repite_ni_falla(monkeypatch):
    monkeypatch.setattr(ia_local, "encendida", lambda: True)
    assert ia_local.encender() is None
    monkeypatch.setattr(ia_local, "encendida", lambda: False)
    monkeypatch.setattr(ia_local, "programa", lambda: None)
    assert ia_local.encender() is None and ia_local.descargar("x") is False
