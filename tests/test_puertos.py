"""Cada adaptador ofrece las operaciones de su puerto, con los mismos parámetros."""
import inspect

import pytest

from asistente.adaptadores.salida.carpeta import CarpetaLocal
from asistente.adaptadores.salida.lectores.documentos import LectorLocal
from asistente.adaptadores.salida.sqlite.repositorio import RepositorioSQLite
from asistente.aplicacion import puertos
from asistente.dominio.busqueda import Filtros
from ejemplos import generar as g
from asistente.adaptadores.salida.lectores.xml import leer_xml

PARES = [
    (puertos.Repositorio, RepositorioSQLite), (puertos.Carpeta, CarpetaLocal), (puertos.LectorDocumentos, LectorLocal),
]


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
