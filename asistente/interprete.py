"""Convierte una pregunta en filtros: primero con reglas y, si no bastan, con un modelo local de Ollama."""
import json
import logging
import re
import urllib.request
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, InvalidOperation

from .almacen import plano
from .consultas import Filtros
from .modelo import MONEDAS
from .reglas import Interpretacion, interpretar

registro = logging.getLogger(__name__)
OLLAMA = "http://127.0.0.1:11434"
ESPERA = 90  # segundos; la primera pregunta incluye cargar el modelo
FUERA_DE_TEMA = "Solo puedo buscar facturas: por fecha, moneda, proveedor, número, monto, detracción o concepto."
CANTIDADES = re.compile(r"\d|\b(?:cien|cientos?|quinientos|mil|miles|millon(?:es)?)\b")

INSTRUCCIONES = """Conviertes una pregunta sobre facturas de compra en filtros de búsqueda. Respondes solo con JSON.
Hoy es {hoy}. Proveedores: {proveedores}.

Campos (usa null si la pregunta no lo menciona; nunca supongas):
- desde, hasta: fechas de emisión AAAA-MM-DD, ambas incluidas.
- moneda: USD o PEN. Si pide las dos, null.
- proveedor: solo si nombra a un proveedor de la lista, aunque lo escriba con errores.
- con_detraccion: true si las pide con detracción, false si las pide sin ella.
- total_minimo, total_maximo: límites del importe total.
- texto_concepto: qué se compró o contrató, con las mismas palabras de la pregunta y en singular. Una o dos palabras.
- agrupar_por_proveedor: true si quiere totales o comparar por proveedor.
- no_admitida: true si no trata de buscar facturas.

Ejemplos:
"lo que gastamos en pintura durante la primera mitad de 2025" -> desde 2025-01-01, hasta 2025-06-30, texto_concepto "pintura"
"a quién le compramos más" -> agrupar_por_proveedor true
"cuéntame un chiste" -> no_admitida true"""


@dataclass
class Respuesta:
    filtros: Filtros
    aviso: str | None = None
    con_ia: bool = False


class SinIA(Exception):
    """Ollama no está abierto o no tiene el modelo."""


class RespuestaInvalida(Exception):
    """El modelo respondió algo que no se puede usar."""


def _esquema(nombres: list[str]) -> dict:
    o_nulo = lambda tipo: {"anyOf": [tipo, {"type": "null"}]}
    fecha = o_nulo({"type": "string", "pattern": r"^20[0-9]{2}-[0-9]{2}-[0-9]{2}$"})
    campos = {
        "desde": fecha, "hasta": fecha, "moneda": o_nulo({"type": "string", "enum": list(MONEDAS)}),
        "proveedor": o_nulo({"type": "string", "enum": nombres}) if nombres else {"type": "null"},
        "con_detraccion": o_nulo({"type": "boolean"}),
        "total_minimo": o_nulo({"type": "number"}), "total_maximo": o_nulo({"type": "number"}),
        "texto_concepto": o_nulo({"type": "string"}),
        "agrupar_por_proveedor": {"type": "boolean"}, "no_admitida": {"type": "boolean"},
    }
    return {"type": "object", "properties": campos, "required": list(campos)}


class Interprete:
    def __init__(self, modelo: str, url: str = OLLAMA):
        if modelo.endswith("cloud"):
            raise ValueError("Ese modelo se ejecuta en la nube. Usa uno descargado, para que los datos no salgan del equipo.")
        self.modelo = modelo
        self.url = url
        # Sin proxy: la petición nunca debe pasar por otro equipo.
        self._red = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _preguntar(self, texto: str, hoy: date, nombres: list[str]) -> dict:
        cuerpo = {
            "model": self.modelo, "stream": False, "keep_alive": "30m", "format": _esquema(nombres),
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 300},
            "messages": [
                {"role": "system", "content": INSTRUCCIONES.format(hoy=hoy.isoformat(), proveedores="; ".join(nombres) or "ninguno")},
                {"role": "user", "content": texto},
            ],
        }
        peticion = urllib.request.Request(
            f"{self.url}/api/chat", json.dumps(cuerpo).encode(), {"Content-Type": "application/json"}
        )
        try:
            with self._red.open(peticion, timeout=ESPERA) as r:
                contenido = json.load(r)["message"]["content"]
        except (OSError, ValueError, KeyError) as error:
            raise SinIA(type(error).__name__) from None
        try:
            datos = json.loads(contenido)
        except ValueError:
            raise RespuestaInvalida("no es JSON") from None
        if not isinstance(datos, dict):
            raise RespuestaInvalida("no es un objeto")
        return datos

    @staticmethod
    def _validar(datos: dict, texto: str, rucs: dict[str, str]) -> dict:
        """Solo pasa lo que tiene la forma correcta y se apoya en lo que escribió la persona."""
        cambios: dict = {}
        try:
            for clave in ("desde", "hasta"):
                if datos.get(clave):
                    cambios[clave] = date.fromisoformat(datos[clave])
            if datos.get("moneda"):
                if datos["moneda"] not in MONEDAS:
                    raise ValueError("moneda")
                cambios["moneda"] = datos["moneda"]
            if datos.get("proveedor"):
                cambios["proveedor"] = rucs[datos["proveedor"]]
            if isinstance(datos.get("con_detraccion"), bool) and "detrac" in texto:
                cambios["con_detraccion"] = datos["con_detraccion"]
            for clave in ("total_minimo", "total_maximo"):
                if datos.get(clave) and CANTIDADES.search(texto):
                    valor = Decimal(str(datos[clave]))
                    if not 0 < valor < Decimal("1e12"):
                        raise ValueError(clave)
                    cambios[clave] = valor
        except (ValueError, TypeError, KeyError, InvalidOperation) as error:
            raise RespuestaInvalida(str(error)) from None
        concepto = plano(str(datos.get("texto_concepto") or "")).strip()
        # Compara el comienzo de cada palabra, para admitir singular y plural.
        if len(concepto) > 2 and all(w[:5] in texto for w in concepto.split()):
            cambios["texto_concepto"] = concepto
        if datos.get("agrupar_por_proveedor") is True:
            cambios["agrupar_por_proveedor"] = True
        return cambios

    def interpretar(self, texto: str, hoy: date, proveedores: list[dict], conceptos: list[str], anteriores: Filtros | None = None) -> Respuesta:
        r = interpretar(texto, hoy, proveedores, conceptos, anteriores)
        if not r.sin_entender:
            return Respuesta(r.filtros, r.aviso)
        rucs = {p["nombre_corto"] or p["razon_legal"]: p["ruc"] for p in proveedores}
        try:
            datos = self._preguntar(texto, hoy, list(rucs))
            if datos.get("no_admitida") is True and not r.cambios:
                return Respuesta(r.filtros, FUERA_DE_TEMA, True)
            cambios = self._validar(datos, plano(texto), rucs)
        except SinIA as error:
            registro.warning("IA no disponible (%s)", error)
            return Respuesta(r.filtros, self._no_entendi(r, "y la IA local no está disponible"))
        except RespuestaInvalida as error:
            registro.warning("Respuesta de la IA descartada (%s)", error)
            return Respuesta(r.filtros, self._no_entendi(r))
        nuevos = {k: v for k, v in cambios.items() if k not in r.cambios and not (k in ("desde", "hasta") and {"desde", "hasta"} & r.cambios.keys())}
        if not nuevos:
            return Respuesta(r.filtros, self._no_entendi(r), True)
        return Respuesta(replace(r.filtros, **nuevos), r.aviso, True)

    @staticmethod
    def _no_entendi(r: Interpretacion, motivo: str = "") -> str:
        inicio = f"No entendí “{r.sin_entender}”{' ' + motivo if motivo else ''}."
        final = "Te muestro el resto de lo que pediste." if r.cambios else "Elige lo que buscas con los menús."
        return " ".join(filter(None, [inicio, final, r.aviso]))
