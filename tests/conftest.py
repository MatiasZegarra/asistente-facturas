import pytest

from asistente.almacen import Almacen


@pytest.fixture
def almacen(tmp_path):
    a = Almacen(tmp_path / "prueba.db")
    yield a
    a.cerrar()


@pytest.fixture
def carpeta(tmp_path):
    c = tmp_path / "facturas"
    c.mkdir()
    return c
