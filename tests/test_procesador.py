from dataclasses import replace

from asistente.procesador import procesar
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
    from asistente import procesador

    original = procesador.leer_xml
    monkeypatch.setattr(procesador, "leer_xml", lambda b: 1 / 0 if b"F001-0306" in b else original(b))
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
