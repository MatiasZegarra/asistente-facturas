"""Corrige errores de tecleo comparando con las palabras que la aplicación conoce."""
import re

from ..dominio.texto import plano


def distancia(a: str, b: str) -> int:
    """Letras cambiadas, de más, de menos o intercambiadas con la vecina."""
    anterior, previa = [], list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        actual = [i]
        for j, y in enumerate(b, 1):
            menor = min(previa[j] + 1, actual[j - 1] + 1, previa[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                menor = min(menor, anterior[j - 2] + 1)
            actual.append(menor)
        anterior, previa = previa, actual
    return previa[-1]


def _parecida(palabra: str, correctas: dict[str, object]) -> str | None:
    """La única palabra conocida a la que se parece, o None si no hay o podría ser más de una."""
    permitidas = 2 if len(palabra) >= 8 else 1
    cerca: dict[int, list[str]] = {}
    for c in correctas:
        if abs(len(c) - len(palabra)) <= permitidas and (c[0] == palabra[0] or len(palabra) >= 8):
            if (d := distancia(palabra, c)) <= permitidas:
                cerca.setdefault(d, []).append(c)
    mejores = cerca[min(cerca)] if cerca else []
    # «setiembre» y «septiembre» son lo mismo: vale cualquiera.
    return mejores[0] if len({correctas[m] for m in mejores}) == 1 else None


def corregir(texto: str, correctas: dict[str, object], conocidas: set[str]) -> tuple[str, dict[str, str]]:
    """Devuelve el texto corregido y los cambios. `correctas` da el significado de cada palabra.

    No toca palabras cortas, con números, conocidas ni lo que va entre comillas.
    """
    cambios: dict[str, str] = {}

    def revisar(m: re.Match) -> str:
        palabra = plano(m[0])
        singular = {palabra.removesuffix("s"), palabra.removesuffix("es")}
        if m[0][0] in "\"“«" or len(palabra) < 5 or not palabra.isalpha() or ({palabra} | singular) & (correctas.keys() | conocidas):
            return m[0]
        correcta = _parecida(palabra, correctas)
        if correcta is None:
            return m[0]
        cambios[m[0]] = correcta
        return correcta

    return re.sub(r"[\"“«][^\"”»]*[\"”»]|\w+", revisar, texto), cambios
