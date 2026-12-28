"""Adaptador del puerto Carpeta: los documentos en el disco. Solo lee."""
from pathlib import Path

from ...dominio.documento import TIPOS


class CarpetaLocal:
    def __init__(self, raiz: Path):
        self._raiz = raiz

    @property
    def nombre(self) -> str:
        return str(self._raiz)

    def existe(self) -> bool:
        return self._raiz.is_dir()

    def archivos(self) -> list[str]:
        """En orden alfabético."""
        rutas = sorted(r for r in self._raiz.rglob("*") if r.suffix.lower() in TIPOS and r.is_file())
        return [r.relative_to(self._raiz).as_posix() for r in rutas]

    def leer(self, archivo: str) -> bytes | None:
        try:
            return (self._raiz / archivo).read_bytes()
        except OSError:
            return None

    def ubicar(self, archivo: str) -> str | None:
        raiz = self._raiz.resolve()
        ruta = (raiz / archivo).resolve()
        return str(ruta) if ruta.is_relative_to(raiz) and ruta.is_file() else None
