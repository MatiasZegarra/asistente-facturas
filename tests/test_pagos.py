"""Estatus y fecha de pago, que la persona marca a mano."""
import io
import time
from dataclasses import replace
from datetime import date
from decimal import Decimal

import openpyxl
import pytest
from fastapi.testclient import TestClient

from asistente.__main__ import construir
from asistente.adaptadores.salida.lectores import documentos
from asistente.adaptadores.salida.lectores.xml import leer_xml
from asistente.aplicacion.buscar import buscar, describir
from asistente.aplicacion.pagar import FacturaInexistente, marcar_varias
from asistente.configuracion import Configuracion
from asistente.dominio.busqueda import Filtros
from ejemplos import generar as g
from tests.piezas import crear_excel, procesar
from tests.test_reglas import NOV, leer

F = g.VALIDAS[0]
DIA = date(2026, 12, 5)


def clave(f):
    return f.ruc, f.clave


@pytest.fixture
def dos(almacen, carpeta):
    for i in range(2):
        g.pdf(g.VALIDAS[i], carpeta / f"{i}.pdf", "carta")
    procesar(carpeta, almacen)
    assert [f.cancelada for f in almacen.facturas()] == [False, False]
    return almacen


def test_marcar_poner_fecha_y_volver_a_blanco(dos):
    a, b = dos.facturas()
    assert dos.marcar_pago(*clave(a), True, None)
    assert [(f.cancelada, f.fecha_pago) for f in dos.facturas()] == [(True, None), (False, None)]
    assert dos.marcar_pago(*clave(a), True, DIA)
    assert dos.facturas()[0].fecha_pago == DIA
    assert dos.marcar_pago(*clave(a), False, None)
    assert [(f.cancelada, f.fecha_pago) for f in dos.facturas()] == [(False, None)] * 2
    assert not dos.marcar_pago(a.ruc, "F999-9", True, None)


def test_la_marca_sobrevive_a_releer_el_pdf_y_a_que_llegue_su_xml(dos, carpeta, monkeypatch):
    a = dos.facturas()[0]
    dos.marcar_pago(*clave(a), True, DIA)
    monkeypatch.setattr(documentos, "VERSION_LECTOR", 99)
    procesar(carpeta, dos)
    assert dos.buscar_referencia(*clave(a)).fecha_pago == DIA
    origen = next(v for v in g.VALIDAS[:2] if v.ruc == a.ruc)
    (carpeta / "a.xml").write_bytes(g.xml(origen))
    procesar(carpeta, dos)
    f = dos.buscar_referencia(*clave(a))
    assert (f.origen, f.cancelada, f.fecha_pago) == ("XML", True, DIA)


def test_filtrar_y_sumar_lo_que_falta_pagar(dos):
    a, b = dos.facturas()
    dos.marcar_pago(*clave(a), True, None)
    assert [f.id for f in buscar(dos, Filtros(cancelada=True)).facturas] == [a.id]
    r = buscar(dos, Filtros(cancelada=False))
    assert [f.id for f in r.facturas] == [b.id] and [t.total for t in r.totales] == [b.total]
    assert len(buscar(dos, Filtros()).facturas) == 2
    assert describir(dos, Filtros(cancelada=True)) == [("Estatus", "Cancelado")]
    assert describir(dos, Filtros(cancelada=False)) == [("Estatus", "Sin cancelar")]


def test_excel_con_estatus_y_fecha(dos):
    a, b = dos.facturas()
    dos.marcar_pago(*clave(a), True, DIA)

    def filas(columnas=None):
        hoja = openpyxl.load_workbook(io.BytesIO(crear_excel(dos, Filtros(), "", columnas)))["Facturas"]
        return [[c.value for c in fila] for fila in hoja.iter_rows(min_row=2)], hoja

    completo, hoja = filas()
    assert [(f[14], f[15] and f[15].date(), f[12]) for f in completo] == [("CANCELADO", DIA, None), (None, None, None)]
    assert [c.value for c in hoja[1]][-2:] == ["ESTATUS", "FECHA DE PAGO"]
    assert hoja["P2"].number_format == "dd/mm/yyyy"
    # Van al final aunque en la pantalla estén en otro lugar.
    hoja = filas(["numero", "estatus", "fecha_pago", "receptor", "total"])[1]
    assert [c.value for c in hoja[1]] == ["NRO. DE FACTURA", "EMITIDA A", "MONEDA", "IMPORTE TOTAL", "ESTATUS", "FECHA DE PAGO"]
    assert [f[1] for f in filas(["numero", "estatus"])[0]] == ["CANCELADO", None]


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("facturas sin cancelar de noviembre", dict(**NOV, cancelada=False)),
        ("facturas pagadas en dólares", dict(cancelada=True, moneda="USD")),
        ("facturas canceladas", dict(cancelada=True)),
        ("facturas pendientes de pago", dict(cancelada=False)),
        ("qué facturas faltan pagar", dict(cancelada=False)),
        ("cuánto me falta cancelar en soles", dict(cancelada=False, moneda="PEN")),
        ("cuánto debemos a Luz Clara", dict(cancelada=False, proveedor="20000000005")),
        ("las que no están pagadas", dict(cancelada=False)),
        ("las que todavía no hemos cancelado", dict(cancelada=False)),
        ("facturas por pagar mayores a 1000", dict(cancelada=False, total_minimo=Decimal(1000))),
        ("facturas que ya se pagaron", dict(cancelada=True)),
        ("facturas con estatus cancelado", dict(cancelada=True)),
        ("facturas con estatus en blanco", dict(cancelada=False)),
        ("facturas canceladas y sin cancelar", {}),
        ("facturas canceldas", dict(cancelada=True)),
    ],
)
def test_preguntas_sobre_el_estatus(texto, esperado):
    r = leer(texto)
    assert r.filtros == Filtros(**esperado) and r.sin_entender == "" and r.aviso is None


def test_seguimiento_con_estatus():
    assert leer("solo las sin cancelar", Filtros(moneda="USD")).filtros == Filtros(moneda="USD", cancelada=False)


@pytest.mark.parametrize("texto", ["facturas pagadas en noviembre", "fecha de pago en noviembre"])
def test_avisa_que_las_fechas_son_de_emision(texto):
    r = leer(texto)
    assert r.filtros.desde == NOV["desde"] and "emisión" in r.aviso


def test_no_conoce_los_vencimientos():
    r = leer("facturas vencidas")
    assert r.filtros == Filtros() and "vencimiento" in r.aviso


@pytest.fixture
def cliente(tmp_path, almacen):
    facturas = tmp_path / "f"
    facturas.mkdir()
    (facturas / "a.xml").write_bytes(g.xml(F))
    app = construir(Configuracion(carpeta_facturas=facturas, carpeta_datos=tmp_path / "datos", modelo=""))
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        c.post("/api/procesar")
        while c.get("/api/estado").json()["proceso"]["activo"]:
            pass
        yield c


def test_api(cliente):
    ver = lambda **filtros: cliente.post("/api/buscar", json={"filtros": filtros}).json()["facturas"]
    f = ver()[0]
    assert (f["cancelada"], f["fecha_pago"]) == (False, None)
    marcar = lambda **datos: cliente.put("/api/pagos", json={"ruc": f["ruc"], "numero": f["numero"], **datos}).status_code
    assert marcar(cancelada=True, fecha_pago="2026-12-05") == 204
    assert [(x["cancelada"], x["fecha_pago"]) for x in ver(cancelada=True)] == [(True, "2026-12-05")] and ver(cancelada=False) == []
    assert marcar(cancelada=False, fecha_pago="2026-12-05") == 422  # sin cancelar no hay fecha
    assert marcar(cancelada=True, fecha_pago="0002-12-05") == 422  # año a medio escribir
    assert marcar(cancelada=True, numero="F999-9") == 404
    assert marcar(cancelada=False) == 204 and ver(cancelada=True) == []
    r = cliente.post("/api/interpretar", json={"pregunta": "facturas sin cancelar"}).json()
    assert r["filtros"]["cancelada"] is False


def test_marcar_varias_respeta_las_ya_canceladas_y_se_puede_deshacer(dos):
    a, b = dos.facturas()
    dos.marcar_pago(*clave(a), True, date(2026, 11, 1))
    todas = [clave(a), clave(b), clave(b)]
    cambiadas = marcar_varias(dos, todas, True, DIA)
    assert cambiadas == {clave(b)}
    assert [f.fecha_pago for f in dos.facturas()] == [date(2026, 11, 1), DIA]
    assert marcar_varias(dos, cambiadas, False) == {clave(b)}
    assert [f.cancelada for f in dos.facturas()] == [True, False]


def test_marcar_varias_guarda_todas_o_ninguna(dos, monkeypatch):
    a, b = dos.facturas()
    with pytest.raises(FacturaInexistente):
        marcar_varias(dos, [clave(a), (a.ruc, "F999-9")], True)
    original = dos.marcar_pago
    with monkeypatch.context() as m, pytest.raises(ZeroDivisionError):
        m.setattr(dos, "marcar_pago", lambda ruc, *r: original(ruc, *r) if ruc == a.ruc else 1 / 0)
        marcar_varias(dos, [clave(a), clave(b)], True)
    assert [f.cancelada for f in dos.facturas()] == [False, False]


def test_api_de_varias(cliente):
    f = cliente.post("/api/buscar", json={"filtros": {}}).json()["facturas"][0]
    una = {"ruc": f["ruc"], "numero": f["numero"]}
    enviar = lambda **datos: cliente.put("/api/pagos/varias", json={"facturas": [una], **datos})
    assert enviar(cancelada=True, fecha_pago="2026-12-05").json() == {"cambiadas": [una]}
    assert enviar(cancelada=True, fecha_pago="2026-12-09").json() == {"cambiadas": []}
    assert cliente.post("/api/buscar", json={"filtros": {}}).json()["facturas"][0]["fecha_pago"] == "2026-12-05"
    assert enviar(cancelada=False).json() == {"cambiadas": [una]}
    assert enviar(cancelada=False, fecha_pago="2026-12-05").status_code == 422
    assert enviar(cancelada=True, facturas=[]).status_code == 422
    assert enviar(cancelada=True, facturas=[una, {**una, "numero": "F999-9"}]).status_code == 404


def test_marcar_miles_es_rapido(almacen):
    base = leer_xml(g.xml(F))
    with almacen.transaccion():
        for i in range(3000):
            almacen.guardar_factura(replace(base, numero=f"F001-{i + 1}"), f"{i}.xml")
    inicio = time.perf_counter()
    assert len(marcar_varias(almacen, [clave(f) for f in almacen.facturas()], True, DIA)) == 3000
    assert time.perf_counter() - inicio < 2
