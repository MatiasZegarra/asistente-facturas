from dataclasses import replace

import pytest

from tests.piezas import procesar
from ejemplos import generar as g


def poner(carpeta, nombre, f):
    (carpeta / nombre).write_bytes(g.xml(f))


def numeros(almacen):
    return sorted(f.numero for f in almacen.facturas())


def motivos(almacen):
    return {a.ruta: a.motivo for a in almacen.archivos("revisar")}


def test_carpeta_completa_y_repetible(almacen, tmp_path):
    g.escribir(tmp_path / "todo")
    procesar(tmp_path / "todo", almacen)
    antes = almacen.volcado()
    assert set(numeros(almacen)) >= {f.numero for f in g.VALIDAS}
    r = procesar(tmp_path / "todo", almacen)
    assert almacen.volcado() == antes and r.nuevas == 0


def test_casos_a_revision(almacen, carpeta):
    poner(carpeta, "a.xml", g.MONTO_NO_CUADRA)
    poner(carpeta, "b.xml", g.NOTA_CREDITO)
    poner(carpeta, "c.xml", g.OTRA_MONEDA)
    (carpeta / "d.xml").write_bytes(b"<roto")
    poner(carpeta, "e.xml", g.VALIDAS[0])
    r = procesar(carpeta, almacen)
    assert numeros(almacen) == ["F001-0298"]
    assert set(motivos(almacen)) == {"a.xml", "b.xml", "c.xml", "d.xml"} and r.revisar == 3  # la nota de crédito no es una factura


def test_duplicada_igual_se_guarda_una_vez(almacen, carpeta):
    poner(carpeta, "a.xml", g.VALIDAS[3])
    poner(carpeta, "b.xml", replace(g.VALIDAS[3], numero="F001-00000305"))
    procesar(carpeta, almacen)
    assert numeros(almacen) == ["F001-0305"] and not motivos(almacen)


def test_mismo_numero_de_otro_proveedor_no_es_duplicado(almacen, carpeta):
    poner(carpeta, "a.xml", g.VALIDAS[3])
    poner(carpeta, "b.xml", replace(g.VALIDAS[3], proveedor="luz"))
    procesar(carpeta, almacen)
    assert len(numeros(almacen)) == 2


def test_duplicada_distinta_conserva_la_primera(almacen, carpeta):
    poner(carpeta, "a.xml", g.VALIDAS[4])
    poner(carpeta, "b.xml", replace(g.VALIDAS[4], lineas=(("Otro", "999.00"),)))
    procesar(carpeta, almacen)
    assert almacen.facturas()[0].importe == 320 and "distintos" in motivos(almacen)["b.xml"]


def test_archivo_corregido_reemplaza(almacen, carpeta):
    poner(carpeta, "a.xml", g.VALIDAS[4])
    procesar(carpeta, almacen)
    poner(carpeta, "a.xml", replace(g.VALIDAS[4], lineas=(("Corregido", "330.00"),)))
    procesar(carpeta, almacen)
    assert [(f.importe, f.concepto) for f in almacen.facturas()] == [(330, "Corregido")]


def test_archivo_que_pasa_a_danado_deja_de_mostrarse(almacen, carpeta):
    poner(carpeta, "a.xml", g.VALIDAS[4])
    procesar(carpeta, almacen)
    (carpeta / "a.xml").write_bytes(b"<roto")
    procesar(carpeta, almacen)
    assert numeros(almacen) == [] and "a.xml" in motivos(almacen)


def test_si_cambia_el_original_la_copia_toma_su_lugar(almacen, carpeta):
    poner(carpeta, "a.xml", g.VALIDAS[4])
    poner(carpeta, "b.xml", g.VALIDAS[4])
    procesar(carpeta, almacen)
    (carpeta / "a.xml").write_bytes(b"<roto")
    procesar(carpeta, almacen)
    assert numeros(almacen) == ["F001-0306"] and set(motivos(almacen)) == {"a.xml"}


def test_borrado_conserva_y_avisa(almacen, carpeta):
    poner(carpeta, "a.xml", g.VALIDAS[4])
    procesar(carpeta, almacen)
    (carpeta / "a.xml").unlink()
    r = procesar(carpeta, almacen)
    assert numeros(almacen) == ["F001-0306"] and r.ausentes == ["a.xml"]


def test_renombrado_no_avisa(almacen, carpeta):
    poner(carpeta, "a.xml", g.VALIDAS[4])
    procesar(carpeta, almacen)
    (carpeta / "a.xml").rename(carpeta / "z.xml")
    r = procesar(carpeta, almacen)
    assert numeros(almacen) == ["F001-0306"] and r.ausentes == []


def test_un_error_inesperado_no_detiene_al_resto(almacen, carpeta, monkeypatch):
    from asistente.adaptadores.salida.lectores import documentos

    original = documentos.leer_xml
    monkeypatch.setattr(documentos, "leer_xml", lambda b: 1 / 0 if b"F001-0306" in b else original(b))
    poner(carpeta, "a.xml", g.VALIDAS[4])
    poner(carpeta, "b.xml", g.VALIDAS[0])
    procesar(carpeta, almacen)
    assert numeros(almacen) == ["F001-0298"] and "inesperado" in motivos(almacen)["a.xml"]


def test_subcarpetas_mayusculas_y_progreso(almacen, carpeta):
    (carpeta / "2026 ñ").mkdir()
    poner(carpeta, "2026 ñ/A.XML", g.VALIDAS[0])
    pasos = []
    procesar(carpeta, almacen, lambda i, n, nombre: pasos.append((i, n, nombre)))
    assert numeros(almacen) == ["F001-0298"] and pasos == [(1, 1, "A.XML")]


def test_nombre_corto_sobrevive_a_reprocesar(almacen, carpeta):
    poner(carpeta, "a.xml", g.VALIDAS[0])
    procesar(carpeta, almacen)
    almacen.poner_nombre_corto("20000000001", "Andina Redes")
    poner(carpeta, "b.xml", g.VALIDAS[3])
    procesar(carpeta, almacen)
    assert {f.nombre for f in almacen.facturas()} == {"Andina Redes"}


def test_renombrado_y_luego_corregido(almacen, carpeta):
    poner(carpeta, "a.xml", g.VALIDAS[4])
    procesar(carpeta, almacen)
    (carpeta / "a.xml").rename(carpeta / "z.xml")
    procesar(carpeta, almacen)
    assert almacen.facturas()[0].archivo == "z.xml"
    poner(carpeta, "z.xml", replace(g.VALIDAS[4], lineas=(("Corregido", "330.00"),)))
    procesar(carpeta, almacen)
    assert [f.importe for f in almacen.facturas()] == [330] and not motivos(almacen)


@pytest.fixture
def abiertos(monkeypatch):
    """Nombre de cada PDF que se abre para leerlo."""
    from asistente.aplicacion import procesar as caso

    nombres, original = [], caso._Lote.pdf
    monkeypatch.setattr(caso._Lote, "pdf", lambda lote, ruta, *r: nombres.append(ruta) or original(lote, ruta, *r))
    return nombres


@pytest.fixture
def con_apartados(almacen, carpeta, abiertos):
    g.pdf(g.VALIDAS[0], carpeta / "recibo.pdf", "recibo")
    g.pdf(g.VALIDAS[1], carpeta / "raro.pdf", "desconocido")
    g.pdf(g.VALIDAS[5], carpeta / "sin-xml.pdf", "otro")
    procesar(carpeta, almacen)
    assert set(abiertos) == {"recibo.pdf", "raro.pdf", "sin-xml.pdf"}
    abiertos.clear()
    return almacen


def test_al_agregar_un_pdf_no_se_reabren_los_apartados(con_apartados, carpeta, abiertos):
    antes = motivos(con_apartados)
    g.pdf(g.VALIDAS[2], carpeta / "nueva.pdf", "carta")
    r = procesar(carpeta, con_apartados)
    assert abiertos == ["nueva.pdf"] and r.nuevas == 1 and motivos(con_apartados) == antes


def test_un_xml_nuevo_resuelve_su_pdf_sin_reabrir_los_recibos(con_apartados, carpeta, abiertos):
    poner(carpeta, "a.xml", g.VALIDAS[5])
    procesar(carpeta, con_apartados)
    assert set(abiertos) == {"raro.pdf", "sin-xml.pdf"}
    assert set(motivos(con_apartados)) == {"recibo.pdf", "raro.pdf"}


def test_un_apartado_que_cambia_se_vuelve_a_leer(con_apartados, carpeta, abiertos):
    g.pdf(g.VALIDAS[0], carpeta / "recibo.pdf", "carta")
    procesar(carpeta, con_apartados)
    assert "recibo.pdf" in abiertos and numeros(con_apartados) == ["F001-0298"]


def test_una_version_nueva_del_lector_vuelve_a_leer_todo(con_apartados, carpeta, abiertos, monkeypatch):
    from asistente.adaptadores.salida.lectores import documentos

    monkeypatch.setattr(documentos, "VERSION_LECTOR", documentos.VERSION_LECTOR + 1)
    procesar(carpeta, con_apartados)
    assert set(abiertos) == {"recibo.pdf", "raro.pdf", "sin-xml.pdf"}


def test_quitar_un_xml_rechazado_libera_su_pdf(almacen, carpeta):
    poner(carpeta, "f.xml", replace(g.VALIDAS[2], total="999.00"))
    g.pdf(g.VALIDAS[2], carpeta / "f.pdf", "carta")
    procesar(carpeta, almacen)
    assert numeros(almacen) == []
    (carpeta / "f.xml").unlink()
    procesar(carpeta, almacen)
    assert numeros(almacen) == ["F001-0077"]


def test_un_fallo_pasajero_se_reintenta(almacen, carpeta, monkeypatch):
    from asistente.adaptadores.salida.lectores import documentos

    g.pdf(g.VALIDAS[2], carpeta / "f.pdf", "carta")
    with monkeypatch.context() as m:
        m.setattr(documentos, "leer_texto", lambda datos: 1 / 0)
        procesar(carpeta, almacen)
    procesar(carpeta, almacen)
    assert numeros(almacen) == ["F001-0077"]


def test_si_se_interrumpe_lo_pendiente_se_lee_la_proxima_vez(con_apartados, carpeta):
    poner(carpeta, "a.xml", g.VALIDAS[5])

    def cortar(i, n, nombre):
        if nombre.endswith(".pdf"):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        procesar(carpeta, con_apartados, cortar)
    procesar(carpeta, con_apartados)
    assert "sin-xml.pdf" not in motivos(con_apartados)
