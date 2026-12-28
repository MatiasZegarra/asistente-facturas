"""Comparación de textos."""
import unicodedata


def plano(texto: str) -> str:
    """Minúsculas y sin tildes, para comparar textos."""
    sin = unicodedata.normalize("NFD", texto.casefold())
    return "".join(c for c in sin if not unicodedata.combining(c))
