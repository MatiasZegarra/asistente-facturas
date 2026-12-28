"""Busca facturas y suma sus totales, siempre separados por moneda."""
from .almacen import Almacen
from .dominio import busqueda
from .dominio.busqueda import Filtros, Resultado, resumir
from .dominio.factura import normalizar_numero
from .dominio.texto import plano


def buscar(almacen: Almacen, filtros: Filtros) -> Resultado:
    condiciones, valores = ["1"], []

    def agregar(sql: str, *v) -> None:
        condiciones.append(sql)
        valores.extend(v)

    if filtros.desde:
        agregar("f.fecha >= ?", filtros.desde.isoformat())
    if filtros.hasta:
        agregar("f.fecha <= ?", filtros.hasta.isoformat())
    if filtros.moneda:
        agregar("f.moneda = ?", filtros.moneda)
    if filtros.proveedor:
        agregar("f.ruc = ?", filtros.proveedor)
    if filtros.numero:
        clave = normalizar_numero(filtros.numero)
        if clave.isdigit():  # solo el correlativo, sin la serie
            agregar("substr(f.clave, instr(f.clave, '-') + 1) = ?", clave)
        else:
            agregar("f.clave = ?", clave)
    if filtros.con_detraccion is not None:
        agregar("(CAST(f.pct_detraccion AS REAL) > 0) = ?", int(filtros.con_detraccion))
    if filtros.total_minimo is not None:
        agregar("f.total >= ?", int(filtros.total_minimo * 100))
    if filtros.total_maximo is not None:
        agregar("f.total <= ?", int(filtros.total_maximo * 100))
    if filtros.texto_concepto:
        agregar(
            "EXISTS (SELECT 1 FROM lineas l WHERE l.factura_id = f.id AND instr(plano(l.descripcion), ?) > 0)",
            plano(filtros.texto_concepto),
        )
    return resumir(almacen.facturas(" AND ".join(condiciones), tuple(valores)), filtros)


def describir(almacen: Almacen, filtros: Filtros) -> list[tuple[str, str]]:
    return busqueda.describir(filtros, {p["ruc"]: p["nombre"] for p in almacen.proveedores()})
