import io
import time

import openpyxl
import pytest
from fastapi.testclient import TestClient

from asistente.configuracion import Configuracion
from asistente.__main__ import construir
from ejemplos import generar as g


@pytest.fixture
def cliente(tmp_path):
    g.escribir(tmp_path / "facturas")
    config = Configuracion(carpeta_facturas=tmp_path / "facturas", carpeta_datos=tmp_path / "datos")
    with TestClient(construir(config), base_url="http://127.0.0.1:8765") as c:
        yield c


def procesar(c):
    assert c.post("/api/procesar").status_code == 202
    for _ in range(200):
        estado = c.get("/api/estado").json()
        if not estado["proceso"]["activo"]:
            return estado
        time.sleep(0.02)
    raise AssertionError("no terminó")


def buscar(c, **filtros):
    return c.post("/api/buscar", json={"filtros": filtros})


def test_estado_antes_y_despues(cliente):
    antes = cliente.get("/api/estado").json()
    assert antes["facturas"] == 0 and antes["nuevos"] > 0
    despues = procesar(cliente)
    assert despues["facturas"] >= 12 and despues["nuevos"] == 0
    assert despues["proceso"]["error"] is None
    assert despues["meses"][0] == "2026-12" and len(despues["proveedores"]) == 5


def test_buscar(cliente):
    procesar(cliente)
    r = buscar(cliente, desde="2026-11-01", hasta="2026-11-30", moneda="USD").json()
    assert len(r["facturas"]) == 4
    assert r["totales"] == [{"moneda": "USD", "facturas": 4, "total": "3451.50", "neto": "3076.26"}]
    f = next(x for x in r["facturas"] if x["numero"] == "F001-0305")
    assert (f["total"], f["detraccion"], f["neto"]) == ("1003.00", "120.36", "882.64")
    assert f["archivo"].endswith(".xml")


@pytest.mark.parametrize("malo", [{"moneda": "EUR"}, {"desde": "ayer"}, {"sql": "1"}, {"proveedor": "x"}, {"total_minimo": "NaN"}])
def test_filtros_invalidos(cliente, malo):
    assert buscar(cliente, **malo).status_code == 422


def test_excel(cliente):
    procesar(cliente)
    r = cliente.post("/api/excel", json={"filtros": {"moneda": "PEN"}, "pregunta": "en soles"})
    assert r.status_code == 200 and ".xlsx" in r.headers["content-disposition"]
    hoja = openpyxl.load_workbook(io.BytesIO(r.content))["Facturas"]
    assert {fila[5].value for fila in hoja.iter_rows(min_row=2)} == {"SOLES"}


def test_revisar_muestra_motivos(cliente):
    procesar(cliente)
    lista = cliente.get("/api/revisar").json()
    assert any(x["archivo"] == "danado.xml" and "dañado" in x["motivo"] for x in lista)


def test_nombre_corto(cliente):
    procesar(cliente)
    assert cliente.put("/api/proveedores/20000000001", json={"nombre_corto": "Andina"}).status_code == 204
    assert buscar(cliente, proveedor="20000000001").json()["facturas"][0]["nombre"] == "Andina"
    assert cliente.put("/api/proveedores/20000000009", json={"nombre_corto": "X"}).status_code == 404


def test_carpeta_inexistente_se_explica(tmp_path):
    config = Configuracion(carpeta_facturas=tmp_path / "nada", carpeta_datos=tmp_path / "datos")
    with TestClient(construir(config), base_url="http://127.0.0.1:8765") as c:
        assert "No existe la carpeta" in c.get("/api/estado").json()["aviso"]
        assert c.post("/api/procesar").status_code == 409


def test_solo_acepta_la_propia_laptop(cliente):
    assert cliente.get("/api/estado", headers={"host": "malo.example"}).status_code == 403
    assert cliente.post("/api/procesar", headers={"origin": "http://malo.example"}).status_code == 403
    assert cliente.get("/api/estado", headers={"origin": "http://127.0.0.1:8765"}).status_code == 200


def test_pantalla_sin_recursos_de_internet(cliente):
    pagina = cliente.get("/")
    assert "default-src 'self'" in pagina.headers["content-security-policy"]
    for ruta in ("/", "/web/app.js", "/web/estilos.css"):
        r = cliente.get(ruta)
        assert r.status_code == 200
        assert "https://" not in r.text and "http://" not in r.text.replace("http://www.w3.org/2000/svg", "")
    assert cliente.get("/docs").status_code == 404


def test_interpretar_con_reglas(cliente):
    procesar(cliente)
    r = cliente.post("/api/interpretar", json={"pregunta": "facturas de noviembre 2026 en dólares"}).json()
    assert (r["filtros"]["desde"], r["filtros"]["moneda"], r["con_ia"]) == ("2026-11-01", "USD", False)
    r = cliente.post("/api/interpretar", json={"pregunta": "solo mayores a 1,000", "anteriores": r["filtros"]}).json()
    assert r["filtros"]["total_minimo"] == "1000" and r["filtros"]["hasta"] == "2026-11-30"
    assert len(buscar(cliente, **r["filtros"]).json()["facturas"]) == 2


def test_ver_pdf_y_diferencias(cliente, tmp_path):
    procesar(cliente)
    por_numero = {f["numero"]: f for f in buscar(cliente).json()["facturas"]}
    r = cliente.get(f"/api/facturas/{por_numero['F001-0305']['id']}/pdf")
    assert r.content.startswith(b"%PDF") and r.headers["content-disposition"].startswith("inline")
    assert por_numero["F001-0305"]["diferencia"] is None and por_numero["E001-47"]["origen"] == "PDF"
    assert "295.00 en el PDF" in por_numero["F001-0091"]["diferencia"]
    assert any("F001-0091" in x["archivo"] for x in cliente.get("/api/revisar").json())
    assert por_numero["F001-0306"]["pdf"] is None
    assert cliente.get(f"/api/facturas/{por_numero['F001-0306']['id']}/pdf").status_code == 404
    (tmp_path / "facturas" / por_numero["F001-0305"]["pdf"]).unlink()
    assert cliente.get(f"/api/facturas/{por_numero['F001-0305']['id']}/pdf").status_code == 404


def test_separa_lo_que_no_es_factura(cliente):
    estado = procesar(cliente)
    lista = cliente.get("/api/revisar").json()
    ajenos = {x["archivo"] for x in lista if x["ajeno"]}
    assert ajenos == {"20000000004-FC01-0003.xml", "constancia-de-pago.pdf"}
    assert (estado["ajenos"], estado["revisar"]) == (2, len(lista) - 2)


def test_el_excel_no_cuenta_lo_que_no_es_factura(cliente):
    procesar(cliente)
    sin_leer = [x for x in cliente.get("/api/revisar").json() if not x["ajeno"] and not x["usada"]]
    libro = openpyxl.load_workbook(io.BytesIO(cliente.post("/api/excel", json={"filtros": {}}).content))
    texto = {f[0]: f[1] for f in libro["Búsqueda"].iter_rows(values_only=True) if f[0]}
    assert texto["Documentos para revisar, no incluidos"] == len(sin_leer)


def test_la_busqueda_dice_a_quien_se_emite(cliente):
    procesar(cliente)
    assert {f["receptor"] for f in buscar(cliente).json()["facturas"]} == {g.RECEPTOR[1]}


def test_excel_con_las_columnas_de_la_pantalla(cliente):
    procesar(cliente)

    def titulos(**datos):
        r = cliente.post("/api/excel", json={"filtros": {"moneda": "PEN"}, **datos})
        return [c.value for c in openpyxl.load_workbook(io.BytesIO(r.content))["Facturas"][1]]

    assert titulos(columnas=["numero", "nombre"]) == ["NRO. DE FACTURA", "RAZÓN SOCIAL"]
    assert len(titulos()) == 16
    for malas in (["otra"], [], ["numero", "numero"]):
        assert cliente.post("/api/excel", json={"filtros": {}, "columnas": malas}).status_code == 422


def test_ver_el_pdf_de_un_documento_apartado(cliente, tmp_path):
    procesar(cliente)
    pdf = lambda ruta: cliente.get("/api/revisar/pdf", params={"archivo": ruta})
    assert pdf("diseno-desconocido.pdf").content.startswith(b"%PDF")
    assert pdf("constancia-de-pago.pdf").status_code == 200
    (tmp_path / "secreto.pdf").write_bytes(b"%PDF")
    for ruta in ("danado.xml", "../secreto.pdf", str(tmp_path / "secreto.pdf"), "no-existe.pdf"):
        assert pdf(ruta).status_code == 404, ruta


def test_no_publica_su_propio_codigo(cliente):
    assert cliente.get("/web/app.js").status_code == 200
    assert cliente.get("/web/servidor.py").status_code == 404
