"""Adaptador del puerto ModeloIA: un modelo de Ollama en este equipo."""
import json
import urllib.request

from ....aplicacion.puertos import RespuestaInvalida, SinIA

OLLAMA = "http://127.0.0.1:11434"
ESPERA = 90  # segundos; la primera pregunta incluye cargar el modelo


class Ollama:
    def __init__(self, modelo: str, url: str = OLLAMA):
        if modelo.endswith("cloud"):
            raise ValueError("Ese modelo se ejecuta en la nube. Usa uno descargado, para que los datos no salgan del equipo.")
        self.modelo = modelo
        self.url = url
        # Sin proxy: la petición nunca debe pasar por otro equipo.
        self._red = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def completar(self, instrucciones: str, texto: str, esquema: dict) -> dict:
        cuerpo = {
            "model": self.modelo, "stream": False, "keep_alive": "30m", "format": esquema,
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 300},
            "messages": [{"role": "system", "content": instrucciones}, {"role": "user", "content": texto}],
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
