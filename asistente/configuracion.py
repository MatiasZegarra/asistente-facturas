"""Rutas propias de cada equipo. Sin config.json se usa la demostración con facturas ficticias."""
import json
from dataclasses import dataclass, fields
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Configuracion:
    carpeta_facturas: Path
    carpeta_datos: Path
    puerto: int = 8765
    modelo: str = "qwen3:4b-instruct"  # vacío: sin IA
    demo: bool = False


def cargar(ruta: Path = RAIZ / "config.json") -> Configuracion:
    if not ruta.exists():
        return Configuracion(RAIZ / "ejemplos" / "facturas", RAIZ / "datos", demo=True)
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8-sig"))
        permitidos = {f.name for f in fields(Configuracion)} - {"demo"}
        if not isinstance(datos, dict) or set(datos) - permitidos:
            raise ValueError(f"solo se admiten: {', '.join(sorted(permitidos))}")
        return Configuracion(
            Path(datos["carpeta_facturas"]), Path(datos["carpeta_datos"]), int(datos.get("puerto", 8765)),
            str(datos.get("modelo", Configuracion.modelo)),
        )
    except (ValueError, KeyError, TypeError) as error:
        raise SystemExit(f"Revisa config.json: {error}") from None
