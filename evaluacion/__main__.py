"""Mide cuántas preguntas se interpretan bien y cuánto tardan.

Uso: python -m evaluacion [modelo] [--nuevas | --errores]

PREGUNTAS sirvió para ajustar las reglas y las instrucciones. NUEVAS se escribió antes de esos
ajustes y no se usó para hacerlos: su resultado se parece más al uso real.
"""
import sys
import time
from datetime import date
from decimal import Decimal

from asistente.configuracion import Configuracion
from asistente.dominio.busqueda import Filtros
from asistente.adaptadores.salida.ollama.modelo import Ollama
from asistente.aplicacion.interpretar import Interprete
from ejemplos import generar as g

HOY = date(2026, 12, 15)
CORTOS = {"redes": "Andina Redes", "limpieza": "Norte Limpieza", "taller": "Taller Vega", "papelera": "Papelera Sur", "luz": "Luz Clara"}
PROVEEDORES = [{"ruc": g.PROVEEDORES[k][0], "razon_legal": g.PROVEEDORES[k][1], "nombre_corto": v} for k, v in CORTOS.items()]
CONCEPTOS = [d for f in g.VALIDAS for d, _ in f.lineas]
RUC = {k: v[0] for k, v in g.PROVEEDORES.items()}


def entre(a, b):
    return dict(desde=date.fromisoformat(a), hasta=date.fromisoformat(b))


NOV = entre("2026-11-01", "2026-11-30")
ANIO = entre("2026-01-01", "2026-12-31")
# (pregunta, filtros esperados). None: debe responder que no es una búsqueda de facturas.
PREGUNTAS = [
    ("facturas de noviembre en dólares", dict(**NOV, moneda="USD")),
    ("muéstrame todo lo de este mes", entre("2026-12-01", "2026-12-31")),
    ("facturas en soles y en dólares del mes pasado", NOV),
    ("todas las de Papelera Sur este año", dict(**ANIO, proveedor=RUC["papelera"])),
    ("facturas con detracción mayores a 1,000", dict(con_detraccion=True, total_minimo=Decimal(1000))),
    ("total por proveedor en soles", dict(moneda="PEN", agrupar_por_proveedor=True)),
    ("la factura F001-305", dict(numero="F001-305")),
    ("facturas sin detracción de octubre", dict(**entre("2026-10-01", "2026-10-31"), con_detraccion=False)),
    ("facturas de limpieza entre 1000 y 5000 soles", dict(texto_concepto="limpieza", total_minimo=Decimal(1000), total_maximo=Decimal(5000), moneda="PEN")),
    ("del 5 al 20 de noviembre", entre("2026-11-05", "2026-11-20")),
    ("facturas de tóner", dict(texto_concepto="toner")),
    ("de octubre a noviembre en dólares", dict(**entre("2026-10-01", "2026-11-30"), moneda="USD")),
    ("facturas del último trimestre", entre("2026-07-01", "2026-09-30")),
    ("cuánto nos facturó Luz Clara en noviembre", dict(**NOV, proveedor=RUC["luz"])),
    ("facturas de menos de 500 dólares", dict(total_maximo=Decimal(500), moneda="USD")),
    ("facturas de la primera quincena de noviembre", entre("2026-11-01", "2026-11-15")),
    ("lo que compramos en el primer semestre", entre("2026-01-01", "2026-06-30")),
    ("comprobantes emitidos desde octubre", dict(desde=date(2026, 10, 1))),
    ("a qué empresa le hemos comprado más en dólares", dict(moneda="USD", agrupar_por_proveedor=True)),
    ("facturas de papelria sur", dict(proveedor=RUC["papelera"])),
    ("facturas en moneda extranjera de noviembre", dict(**NOV, moneda="USD")),
    ("facturas en moneda nacional", dict(moneda="PEN")),
    ("facturas que superen los tres mil soles", dict(total_minimo=Decimal(3000), moneda="PEN")),
    ("quiero ver las reparaciones que contratamos", dict(texto_concepto="reparacion")),
    ("lo del taller vega que pase de 500", dict(proveedor=RUC["taller"], total_minimo=Decimal(500))),
    ("servicios de internet contratados con Andina", dict(proveedor=RUC["redes"], texto_concepto="internet")),
    ("compara lo que gastamos con cada proveedor en noviembre", dict(**NOV, agrupar_por_proveedor=True)),
    ("facturas de seguridad y vigilancia", dict(texto_concepto="vigilancia")),
    ("cuéntame un chiste", None),
    ("qué clima hará mañana en Lima", None),
]

NUEVAS = [
    ("pásame lo de octubre en soles", dict(**entre("2026-10-01", "2026-10-31"), moneda="PEN")),
    ("facturas emitidas hasta el 15 de noviembre", dict(hasta=date(2026, 11, 15))),
    ("lo que nos cobró Norte Limpieza en el segundo semestre", dict(**entre("2026-07-01", "2026-12-31"), proveedor=RUC["limpieza"])),
    ("qué facturas llegaron la última semana de noviembre", entre("2026-11-24", "2026-11-30")),
    ("facturas de andnia redes", dict(proveedor=RUC["redes"])),
    ("compras chicas, de no más de 300 soles", dict(total_maximo=Decimal(300), moneda="PEN")),
    ("facturas que no lleguen a mil dólares", dict(total_maximo=Decimal(1000), moneda="USD")),
    ("cuáles están afectas a detracción", dict(con_detraccion=True)),
    ("facturas en billetes verdes", dict(moneda="USD")),
    ("ranking de proveedores de este año", dict(**ANIO, agrupar_por_proveedor=True)),
    ("quién nos facturó más en noviembre", dict(**NOV, agrupar_por_proveedor=True)),
    ("alquileres de equipos", dict(texto_concepto="alquiler")),
    ("todo lo que tenga que ver con luminarias", dict(texto_concepto="luminaria")),
    ("gastos en internet del mes pasado", dict(**NOV, texto_concepto="internet")),
    ("facturas de noviembre que pasen los 2 mil soles", dict(**NOV, total_minimo=Decimal(2000), moneda="PEN")),
    ("facturas del primer trimestre de 2026", entre("2026-01-01", "2026-03-31")),
    ("lo de Luz Clara sin detracción", dict(proveedor=RUC["luz"], con_detraccion=False)),
    ("cuánto gastamos en total en dólares", dict(moneda="USD")),
    ("escríbeme un correo para mi jefe", None),
    ("cuál es la capital de Francia", None),
]

# Errores de tecleo. También se escribieron antes de probar el corrector.
ERRORES = [
    ("facturas de octuvre", dict(desde=date(2026, 10, 1), hasta=date(2026, 10, 31))),
    ("facturas de novienbre en dolres", dict(**NOV, moneda="USD")),
    ("facturas de limpiesa", dict(texto_concepto="limpieza")),
    ("facturas de setimbre", entre("2026-09-01", "2026-09-30")),
    ("facturas de papelria sur", dict(proveedor=RUC["papelera"])),
    ("facturas con detracion", dict(con_detraccion=True)),
    ("total por provedor en soless", dict(moneda="PEN", agrupar_por_proveedor=True)),
    ("facturas de nobiembre mallores a 1000", dict(**NOV, total_minimo=Decimal(1000))),
    ("faturas de andnia redes", dict(proveedor=RUC["redes"])),
    ("factuas de interent", dict(texto_concepto="internet")),
    ("facturas del mes pasdo", NOV),
    ("facturas de dicimbre sin detracsion", dict(**entre("2026-12-01", "2026-12-31"), con_detraccion=False)),
]


def correcta(esperado, r) -> bool:
    if esperado is None:
        return r.filtros == Filtros() and bool(r.aviso)
    e = Filtros(**esperado)
    if e.texto_concepto and r.filtros.texto_concepto and e.texto_concepto in r.filtros.texto_concepto:
        # Vale un concepto algo más largo, si encuentra las mismas líneas.
        from asistente.dominio.texto import plano
        lineas = lambda t: [c for c in CONCEPTOS if t in plano(c)]
        if lineas(e.texto_concepto) == lineas(r.filtros.texto_concepto):
            r.filtros = type(e)(**{**vars(r.filtros), "texto_concepto": e.texto_concepto})
    return r.filtros == e


def main() -> None:
    argumentos = [a for a in sys.argv[1:] if not a.startswith("--")]
    preguntas = NUEVAS if "--nuevas" in sys.argv else ERRORES if "--errores" in sys.argv else PREGUNTAS
    modelo = argumentos[0] if argumentos else Configuracion.modelo
    ia = Interprete(Ollama(modelo))
    bien, tiempos = 0, []
    for texto, esperado in preguntas:
        inicio = time.perf_counter()
        r = ia.interpretar(texto, HOY, PROVEEDORES, CONCEPTOS)
        segundos = time.perf_counter() - inicio
        if r.con_ia or segundos > 0.5:
            tiempos.append(segundos)
        ok = correcta(esperado, r)
        bien += ok
        print(f"{'bien' if ok else 'MAL '} {'IA    ' if r.con_ia else 'reglas'} {segundos:5.1f} s  {texto}")
        if not ok:
            print("       esperaba", esperado, "\n       obtuve  ", {k: v for k, v in vars(r.filtros).items() if v not in (None, False)}, "|", r.aviso)
    print(f"\n{modelo}: {bien} de {len(preguntas)} correctas")
    if tiempos:
        print(f"IA usada en {len(tiempos)} preguntas: mediana {sorted(tiempos)[len(tiempos) // 2]:.1f} s, máximo {max(tiempos):.1f} s")


if __name__ == "__main__":
    main()
