import json
import threading
from datetime import date
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from asistente.dominio.busqueda import Filtros
from asistente.interprete import Interprete
from tests.test_reglas import CONCEPTOS, HOY, NOV, PROVEEDORES

NADA = dict.fromkeys(["desde", "hasta", "moneda", "proveedor", "con_detraccion", "total_minimo", "total_maximo", "texto_concepto"]) | {
    "agrupar_por_proveedor": False, "no_admitida": False,
}


@pytest.fixture
def ollama():
    """Un Ollama falso que responde lo que diga la prueba y anota lo que recibe."""
    class Falso(BaseHTTPRequestHandler):
        respuesta, estado, recibidos = {}, 200, []

        def do_POST(self):
            Falso.recibidos.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            contenido = Falso.respuesta if isinstance(Falso.respuesta, str) else json.dumps(NADA | Falso.respuesta)
            self.send_response(Falso.estado)
            self.end_headers()
            self.wfile.write(json.dumps({"message": {"content": contenido}}).encode())

        def log_message(self, *a):
            pass

    servidor = HTTPServer(("127.0.0.1", 0), Falso)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    Falso.url = f"http://127.0.0.1:{servidor.server_port}"
    yield Falso
    servidor.shutdown()
    servidor.server_close()


def leer(ollama, texto, anteriores=None):
    return Interprete("modelo", ollama.url).interpretar(texto, HOY, PROVEEDORES, CONCEPTOS, anteriores)


def test_no_usa_la_ia_si_bastan_las_reglas(ollama):
    r = leer(ollama, "facturas de noviembre en dólares")
    assert r.filtros == Filtros(**NOV, moneda="USD") and not r.con_ia and ollama.recibidos == []


def test_la_ia_completa_lo_que_falta(ollama):
    ollama.respuesta = {"texto_concepto": "mantenimiento", "moneda": "PEN"}
    r = leer(ollama, "gastos de noviembre en dólares relativos a mantenimiento")
    # Lo que las reglas entendieron (dólares) prevalece sobre la IA.
    assert r.filtros == Filtros(**NOV, moneda="USD", texto_concepto="mantenimiento") and r.con_ia and r.aviso is None


def test_convierte_nombre_de_proveedor_en_ruc(ollama):
    ollama.respuesta = {"proveedor": "Luz Clara"}
    assert leer(ollama, "lo del electricista").filtros == Filtros(proveedor="20000000005")


def test_descarta_lo_que_la_persona_no_dijo(ollama):
    ollama.respuesta = {"total_minimo": 500, "texto_concepto": "consultoría"}
    r = leer(ollama, "algo rarísimo")
    assert r.filtros == Filtros() and "rarisimo" in r.aviso


def test_seguimiento_conserva_lo_anterior(ollama):
    ollama.respuesta = {"texto_concepto": "mantenimiento"}
    r = leer(ollama, "solo lo relativo a mantenimiento", Filtros(moneda="USD"))
    assert r.filtros == Filtros(moneda="USD", texto_concepto="mantenimiento")


def test_pregunta_fuera_de_tema(ollama):
    ollama.respuesta = {"no_admitida": True, "moneda": "USD"}
    r = leer(ollama, "qué clima hará mañana")
    assert r.filtros == Filtros() and "facturas" in r.aviso


@pytest.mark.parametrize("respuesta, estado", [("no es json", 200), ("[]", 200), ({"desde": "ayer"}, 200), ({"moneda": "EUR"}, 200), ({}, 500)])
def test_respuesta_mala_no_rompe_y_conserva_las_reglas(ollama, respuesta, estado):
    ollama.respuesta, ollama.estado = respuesta, estado
    r = leer(ollama, "facturas de noviembre de cosas varias")
    assert r.filtros == Filtros(**NOV) and "cosas varias" in r.aviso


def test_sin_ollama_se_explica():
    r = Interprete("modelo", "http://127.0.0.1:9").interpretar("facturas de noviembre de cosas varias", HOY, PROVEEDORES, CONCEPTOS)
    assert r.filtros == Filtros(**NOV) and "no está disponible" in r.aviso


def test_sin_ia_elegida_no_la_menciona():
    r = Interprete("").interpretar("facturas de noviembre de cosas varias", HOY, PROVEEDORES, CONCEPTOS)
    assert r.filtros == Filtros(**NOV) and "cosas varias" in r.aviso and "IA" not in r.aviso


def test_no_envia_montos_ni_conceptos(ollama):
    leer(ollama, "algo rarísimo")
    enviado = json.dumps(ollama.recibidos[0], ensure_ascii=False)
    assert "Tóner" not in enviado and "Andina Redes" in enviado


@pytest.mark.parametrize("modelo", ["gpt-oss:120b-cloud", "algo:cloud"])
def test_rechaza_modelos_en_la_nube(modelo):
    with pytest.raises(ValueError, match="nube"):
        Interprete(modelo)


def test_quita_lo_que_la_ia_rellena_de_mas(ollama):
    ollama.respuesta = {"proveedor": "Andina Redes", "texto_concepto": "andnia", "agrupar_por_proveedor": True}
    assert leer(ollama, "facturas de andnia").filtros == Filtros(proveedor="20000000001")


def test_descarta_limites_contradictorios(ollama):
    ollama.respuesta = {"total_minimo": 900, "total_maximo": 100, "moneda": "USD"}
    assert leer(ollama, "cosas alrededor de 900 verdes").filtros == Filtros(moneda="USD")
