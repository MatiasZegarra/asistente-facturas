from pathlib import Path

from asistente.adaptadores.salida.carpeta import CarpetaLocal


def test_lista_solo_documentos_y_con_ruta_relativa(tmp_path):
    (tmp_path / "2026 ñ").mkdir()
    for nombre in ("b.pdf", "2026 ñ/A.XML", "nota.txt"):
        (tmp_path / nombre).write_bytes(b"x")
    assert sorted(CarpetaLocal(tmp_path).archivos()) == ["2026 ñ/A.XML", "b.pdf"]


def test_leer_un_archivo_que_no_se_puede_abrir(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"x")
    carpeta = CarpetaLocal(tmp_path)
    assert carpeta.leer("a.pdf") == b"x" and carpeta.leer("no-existe.pdf") is None


def test_no_ubica_nada_fuera_de_la_carpeta(tmp_path):
    dentro = tmp_path / "facturas"
    dentro.mkdir()
    (dentro / "a.pdf").write_bytes(b"x")
    (tmp_path / "secreto.pdf").write_bytes(b"x")
    carpeta = CarpetaLocal(dentro)
    assert Path(carpeta.ubicar("a.pdf")) == (dentro / "a.pdf").resolve()
    for ruta in ("../secreto.pdf", str(tmp_path / "secreto.pdf"), "no-existe.pdf", ""):
        assert carpeta.ubicar(ruta) is None, ruta


def test_carpeta_que_no_existe(tmp_path):
    carpeta = CarpetaLocal(tmp_path / "x")
    assert not carpeta.existe() and carpeta.nombre == str(tmp_path / "x")
