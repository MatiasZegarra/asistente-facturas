"""Toma del Excel de trabajo el nombre corto de cada proveedor. Solo lee; no cambia el Excel."""
from collections import Counter
from pathlib import Path

import openpyxl

from ....dominio.texto import plano


def leer_nombres(ruta: Path) -> dict[str, str]:
    """RUC y nombre más usado. Busca la fila que tiene los títulos RUC y RAZÓN SOCIAL."""
    libro = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    try:
        for hoja in libro.worksheets:
            columnas = None
            usos: dict[str, Counter] = {}
            for i, fila in enumerate(hoja.iter_rows(values_only=True)):
                if columnas is None:
                    titulos = [" ".join(plano(str(v or "")).split()) for v in fila]
                    if "ruc" in titulos and "razon social" in titulos:
                        columnas = titulos.index("ruc"), titulos.index("razon social")
                    elif i >= 30:
                        break
                    continue
                ruc, nombre = (fila[c] if c < len(fila) else None for c in columnas)
                ruc = str(int(ruc)) if isinstance(ruc, float) else str(ruc or "").strip()
                nombre = " ".join(str(nombre or "").split())
                if len(ruc) == 11 and ruc.isdigit() and nombre:
                    usos.setdefault(ruc, Counter())[nombre] += 1
            if usos:
                return {ruc: c.most_common(1)[0][0] for ruc, c in usos.items()}
        return {}
    finally:
        libro.close()
