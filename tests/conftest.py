import pytest

from asistente.adaptadores.salida.sqlite.repositorio import RepositorioSQLite


@pytest.fixture
def almacen(tmp_path):
    a = RepositorioSQLite(tmp_path / "prueba.db")
    yield a
    a.cerrar()


@pytest.fixture
def carpeta(tmp_path):
    c = tmp_path / "facturas"
    c.mkdir()
    return c
