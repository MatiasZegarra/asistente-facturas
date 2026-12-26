import json

import pytest

from asistente.configuracion import cargar


def test_sin_archivo_usa_la_demostracion(tmp_path):
    c = cargar(tmp_path / "config.json")
    assert c.demo and c.carpeta_facturas.name == "facturas" and c.carpeta_facturas.is_dir()


def test_lee_rutas_y_acepta_marca_de_windows(tmp_path):
    ruta = tmp_path / "config.json"
    datos = {"carpeta_facturas": str(tmp_path / "ñ"), "carpeta_datos": str(tmp_path / "d"), "puerto": 9000}
    ruta.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8-sig")
    c = cargar(ruta)
    assert not c.demo and c.carpeta_facturas == tmp_path / "ñ" and c.puerto == 9000


@pytest.mark.parametrize("texto", ["{", "[]", '{"carpeta_facturas": "x"}', '{"carpeta_facturas":"a","carpeta_datos":"b","otro":1}'])
def test_explica_configuracion_mala(tmp_path, texto):
    ruta = tmp_path / "config.json"
    ruta.write_text(texto, encoding="utf-8")
    with pytest.raises(SystemExit, match="config.json"):
        cargar(ruta)
