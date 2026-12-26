from lxml import etree

from ejemplos import generar as g


def test_genera_todos_los_casos(tmp_path):
    g.escribir(tmp_path)
    assert len(list(tmp_path.glob("*.xml"))) == 19
    assert len(list(tmp_path.glob("*.pdf"))) == 8


def test_xml_bien_formado_y_montos():
    f = g.VALIDAS[0]
    raiz = etree.fromstring(g.xml(f))
    assert etree.QName(raiz).localname == "Invoice"
    assert (str(f.importe), str(f.monto_igv), str(f.monto_total)) == ("850.00", "153.00", "1003.00")


def test_es_reproducible(tmp_path):
    g.escribir(tmp_path / "a")
    g.escribir(tmp_path / "b")
    for a in (tmp_path / "a").iterdir():
        assert a.read_bytes() == (tmp_path / "b" / a.name).read_bytes(), a.name
