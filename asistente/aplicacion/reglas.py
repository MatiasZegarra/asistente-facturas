"""Entiende las preguntas habituales sin IA.

Cada regla reconoce una parte del texto y la retira. Lo que sobra es lo que no se entendió:
si no sobra nada, la IA no hace falta.
"""
import calendar
import re
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal

from ..dominio.texto import plano
from ..dominio.busqueda import Filtros
from .ortografia import corregir

AVISO_VENCIDAS = "La aplicación no conoce las fechas de vencimiento. Te muestro las facturas sin tenerlo en cuenta."
AVISO_EMISION = "Las fechas se buscan por emisión, no por fecha de pago."
_AUXILIARES = r"(?:(?:se|me|nos|le|les|ha|han|he|hemos|est[ea]n?|fue|fueron|sido|ya) )*"
_PAGAR = r"(?:pagar|cancelar)"
_PAGADO = r"(?:(?:pag|cancel)(?:ad[oa]s?|amos|aron)|pague|cancele)"
SIN_CANCELAR = (
    rf"\b(?:pendientes?(?: (?:de|por) (?:pago|cancelacion|{_PAGAR}))?|falta[n]?(?: por)? {_PAGAR}|(?:por|sin) {_PAGAR}|impag[oa]s?|en blanco"
    rf"|deb(?:o|emos)|(?:que )?(?:(?:aun|todavia) )?no {_AUXILIARES}{_PAGADO})\b"
)
CANCELADAS = rf"\b(?:que )?{_AUXILIARES}(?:{_PAGADO}|(?<=se )(?:pago|cancelo))\b"
MESES = {
    m: i
    for i, nombres in enumerate(
        ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre setiembre", "octubre", "noviembre", "diciembre"), 1
    )
    for m in nombres.split()
}
# Palabras de relleno, que no cambian la búsqueda.
RELLENO = set(
    "a afecta afectas afecto afectos al algo algun alguna algunas aparecen aqui busca buscame buscar cada compra compras comprobante comprobantes con cual cuales "
    "cuando cuanta cuantas cuanto cuantos cuyo da dame de del descarga descargar deme desde donde e el ella ellas ellos emitida emitidas emitido emitidos emitio "
    "en encuentra es esa esas ese eso esos esta estan este esto excel facturado facturaron facturacion facturo factura facturas favor fecha "
    "fechas fue fueron gasto gastamos gaste han hasta hay he hemos importe la las lista listado listame lo los me mes meses mi mis monto montos "
    "muestra muestrame mostrar necesito neto nos o obtener para pasame por porfavor proveedor proveedores puedes que quiero quisiera "
    "recibi recibidas recibimos resumen ruc saber saca sacame se sea sean ser son su suma suman sus tenemos tengo tiene tienen "
    "toda todas todo todos total totales tu un una unas uno unos ver y ya".split()
)
GENERICAS = set("servicios servicio empresa comercial compania corporacion grupo peru general generales sociedad anonima cerrada hijos industrias".split())
# Se corrigen hacia estas palabras; las otras son correctas y no deben «corregirse».
CLAVE = "cancelada canceladas cancelar factura facturas dolares soles moneda monedas ambas detraccion proveedor proveedores trimestre semestre quincena pasado anterior ultimo mayores menores".split()
OTRAS = set(
    "cancelado cancelados cancelamos cancelaron cancele cancelo cancelacion pague debemos impaga impagas impago impagos todavia blanco dolar extranjera nacional americanos nuevos primer primera segundo segunda tercer cuarto presente cualquier empresas mayor menor superior superiores "
    "inferior inferiores igual iguales minimo maximo entre partir superen supere superan pasen pase pasan excedan exceda pendiente pendientes pagada "
    "pagadas pagado pagados pagar pagamos pagaron falta faltan vencida vencidas estado estatus numero semana semanas solamente unicamente ahora tambien "
    "ademas agrupado agrupada agrupadas agrupar compara comparar ranking quien quienes contienen contenga sobre relacionado relacionada compramos gastamos "
    "contratamos cobro cobraron llegaron cuanto entero medio enteros marca marco ultima ultimas ultimos".split()
)
SEGUIMIENTO = re.compile(r"^(solo|solamente|unicamente|y|e|ahora|pero|tambien|ademas|de esas|de estas|de esos)\b")
MES = "(" + "|".join(MESES) + ")"
ORDINAL = {"primer": 1, "primera": 1, "segundo": 2, "segunda": 2, "tercer": 3, "cuarto": 4}
CIFRAS = {"dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "quince": 15, "veinte": 20, "treinta": 30, "cincuenta": 50, "cien": 100}
ANIO = r"(?:\s+(?:del?\s+)?(20\d\d))?"
NUMERO = r"(?:los\s+|las\s+)?((?:us\$|s/\.?|\$)?\s*\d[\d,.]*(?:\s*mil\b)?)"
FECHA = r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})"


@dataclass
class Interpretacion:
    filtros: Filtros
    cambios: dict = field(default_factory=dict)  # solo lo reconocido en este texto
    sin_entender: str = ""
    aviso: str | None = None
    seguimiento: bool = False
    texto: str = ""  # la pregunta, ya sin errores de tecleo
    correcciones: dict = field(default_factory=dict)


def _fin_de_mes(anio: int, mes: int) -> date:
    return date(anio, mes, calendar.monthrange(anio, mes)[1])


def _monto(texto: str) -> Decimal | None:
    limpio = re.sub(r"us\$|s/\.?|\$|\s", "", texto)
    mil = limpio.endswith("mil")
    limpio = limpio.removesuffix("mil").rstrip(".,")
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", limpio):  # 1.000 como separador de miles
        limpio = limpio.replace(".", "")
    limpio = limpio.replace(",", "")
    if not re.fullmatch(r"\d{1,10}(\.\d{1,2})?", limpio):
        return None
    return Decimal(limpio) * (1000 if mil else 1)


def forma_en(texto: str, conceptos: list[str]) -> str | None:
    """El texto, o su singular, si aparece en algún concepto."""
    for forma in dict.fromkeys((texto, texto.removesuffix("s"), texto.removesuffix("es"))):
        final = r"\b" if forma == texto else ""
        if len(forma) > 2 and any(re.search(rf"\b{re.escape(forma)}{final}", plano(c)) for c in conceptos):
            return forma
    return None


class _Lector:
    def __init__(self, texto: str, hoy: date):
        self.texto = f" {' '.join(plano(texto).split())} "
        self.hoy = hoy
        self.cambios: dict = {}
        self.vencidas = self.fecha_pago = False

    def tomar(self, patron: str, accion) -> None:
        """Retira cada coincidencia cuya acción no devuelva False."""
        self.texto = re.sub(patron, lambda m: m[0] if accion(m) is False else " | ", self.texto)

    def poner(self, **cambios) -> None:
        self.cambios.update(cambios)

    # Fechas
    def _anio(self, mes: int, anio: str | None) -> int:
        """Sin año, un mes es el más reciente que ya empezó."""
        return int(anio) if anio else self.hoy.year - (mes > self.hoy.month)

    def _meses(self, m1: str, a1: str | None, m2: str, a2: str | None) -> None:
        i, f = MESES[m1], MESES[m2]
        fin = self._anio(f, a2)
        inicio = int(a1) if a1 else fin - (i > f)
        self.poner(desde=date(inicio, i, 1), hasta=_fin_de_mes(fin, f))

    def _seguidos(self, m) -> bool | None:
        """Octubre y noviembre es un periodo; octubre y diciembre no lo es."""
        if (MESES[m[3]] - MESES[m[1]]) % 12 != 1:
            self.sueltos = True
            return False
        self._meses(*m.groups())

    def _dias(self, *partes) -> bool | None:
        try:
            fechas = [date(int(a), int(m), int(d)) for d, m, a in partes]
        except ValueError:
            return False
        self.poner(desde=min(fechas), hasta=max(fechas))

    def _un_limite(self, clave: str, m) -> bool | None:
        return self._un_dia(clave, *m.groups())

    def _un_dia(self, clave: str, dia, mes, anio) -> bool | None:
        try:
            self.poner(**{clave: date(int(anio), int(mes), int(dia))})
        except ValueError:
            return False

    def _mes_unico(self, m) -> None:
        self._meses(m[1], m[2], m[1], m[2])

    def _quincena(self, m) -> None:
        mes = MESES[m[2]]
        anio = self._anio(mes, m[3])
        if m[1] == "primera":
            self.poner(desde=date(anio, mes, 1), hasta=date(anio, mes, 15))
        else:
            self.poner(desde=date(anio, mes, 16), hasta=_fin_de_mes(anio, mes))

    def _parte(self, cual: int, meses: int, anio: str | None) -> None:
        """Semestre o trimestre número `cual` del año."""
        fin = cual * meses
        a = self._anio(fin - meses + 1, anio)
        self.poner(desde=date(a, fin - meses + 1, 1), hasta=_fin_de_mes(a, fin))

    def fechas(self) -> None:
        h = self.hoy
        self.sueltos = False
        anterior = date(h.year, h.month, 1) - timedelta(days=1)
        t = (h.month - 1) // 3  # trimestre actual, desde 0
        at, tt = (h.year, t - 1) if t else (h.year - 1, 3)
        dia_mes = lambda d, m, a: (d, MESES[m], self._anio(MESES[m], a))

        self.tomar(rf"\b(?:del?|entre)?\s*(?:el\s+)?{FECHA}\s+(?:al?|y|hasta)\s+(?:el\s+)?{FECHA}", lambda m: self._dias(m.groups()[:3], m.groups()[3:]))
        self.tomar(rf"\b(?:desde|a partir)\s+(?:del?\s+)?(?:el\s+)?{FECHA}", lambda m: self._un_limite("desde", m))
        self.tomar(rf"\bhasta\s+(?:el\s+)?{FECHA}", lambda m: self._un_limite("hasta", m))
        self.tomar(FECHA, lambda m: self._dias(m.groups()))
        self.tomar(rf"\b(\d{{1,2}})\s+(?:al?|y)\s+(?:el\s+)?(\d{{1,2}})\s+de\s+{MES}\b{ANIO}", lambda m: self._dias(dia_mes(m[1], m[3], m[4]), dia_mes(m[2], m[3], m[4])))
        for inicio, clave in ((r"(?:desde|a partir)\s+(?:del?\s+)?", "desde"), (r"hasta\s+", "hasta")):
            self.tomar(rf"\b{inicio}(?:el\s+)?(\d{{1,2}})\s+de\s+{MES}\b{ANIO}", lambda m, c=clave: self._un_dia(c, *dia_mes(m[1], m[2], m[3])))
        self.tomar(rf"\b(\d{{1,2}})\s+de\s+{MES}\b{ANIO}", lambda m: self._dias(dia_mes(m[1], m[2], m[3])))
        self.tomar(rf"\b{MES}{ANIO}\s+(?:a|al|hasta)\s+{MES}\b{ANIO}", lambda m: self._meses(*m.groups()))
        self.tomar(rf"\bentre\s+{MES}{ANIO}\s+y\s+{MES}\b{ANIO}", lambda m: self._meses(*m.groups()))
        self.tomar(rf"\b{MES}{ANIO}\s+y\s+{MES}\b{ANIO}", self._seguidos)
        self.tomar(rf"\b(primera|segunda) quincena\s+(?:del?\s+)?{MES}\b{ANIO}", self._quincena)
        self.tomar(rf"\b(?:desde|a partir de)\s+{MES}\b{ANIO}", lambda m: self.poner(desde=date(self._anio(MESES[m[1]], m[2]), MESES[m[1]], 1)))
        self.tomar(rf"\bhasta\s+{MES}\b{ANIO}", lambda m: self.poner(hasta=_fin_de_mes(self._anio(MESES[m[1]], m[2]), MESES[m[1]])))
        self.tomar(rf"\b(primer|segundo) semestre\b{ANIO}", lambda m: self._parte(ORDINAL[m[1]], 6, m[2]))
        self.tomar(rf"\b(primer|segundo|tercer|cuarto) trimestre\b{ANIO}", lambda m: self._parte(ORDINAL[m[1]], 3, m[2]))
        if not self.sueltos:
            self.tomar(rf"\b{MES}\b{ANIO}", self._mes_unico)
        self.tomar(r"\b(?:este|presente) mes\b", lambda m: self.poner(desde=h.replace(day=1), hasta=_fin_de_mes(h.year, h.month)))
        self.tomar(r"\b(?:mes (?:pasado|anterior)|ultimo mes)\b", lambda m: self.poner(desde=anterior.replace(day=1), hasta=anterior))
        self.tomar(r"\beste ano\b", lambda m: self.poner(desde=date(h.year, 1, 1), hasta=date(h.year, 12, 31)))
        self.tomar(r"\bano (?:pasado|anterior)\b", lambda m: self.poner(desde=date(h.year - 1, 1, 1), hasta=date(h.year - 1, 12, 31)))
        self.tomar(r"\beste trimestre\b", lambda m: self.poner(desde=date(h.year, t * 3 + 1, 1), hasta=_fin_de_mes(h.year, t * 3 + 3)))
        self.tomar(r"\b(?:ultimo trimestre|trimestre (?:pasado|anterior))\b", lambda m: self.poner(desde=date(at, tt * 3 + 1, 1), hasta=_fin_de_mes(at, tt * 3 + 3)))
        self.tomar(r"\bultimos (\d{1,3}) dias\b", lambda m: self.poner(desde=h - timedelta(days=int(m[1])), hasta=h))
        self.tomar(r"\bhoy\b", lambda m: self.poner(desde=h, hasta=h))
        self.tomar(r"\bayer\b", lambda m: self.poner(desde=h - timedelta(days=1), hasta=h - timedelta(days=1)))

    def anio_suelto(self) -> None:
        self.tomar(r"\b(?:ano\s+)?(20\d\d)\b", lambda m: False if "desde" in self.cambios else self.poner(desde=date(int(m[1]), 1, 1), hasta=date(int(m[1]), 12, 31)))

    # Resto de filtros
    def numero(self) -> None:
        self.tomar(r"\b([a-z][a-z0-9]{3})\s?-\s?(\d{1,8})\b", lambda m: self.poner(numero=f"{m[1]}-{m[2]}".upper()))
        self.tomar(r"\b(?:factura|numero|nro\.?|n°)\s+(?:(?:numero|nro\.?|n°)\s*)?(?!20\d\d\b)(\d{1,8})\b", lambda m: self.poner(numero=m[1]))

    def montos(self) -> None:
        self.texto = re.sub(rf"\b({'|'.join(CIFRAS)}) mil\b", lambda m: f"{CIFRAS[m[1]]} mil", self.texto)
        self.texto = re.sub(r"(?<!\d )(?<!\d)\bmil\b", "1 mil", self.texto)

        def limite(clave: str, grupo: int = 1):
            def accion(m):
                valor = _monto(m[grupo])
                if valor is None:
                    return False
                self.poner(**{clave: valor})
                self._simbolo(m[0])
            return accion

        def entre(m):
            a, b = _monto(m[1]), _monto(m[2])
            if a is None or b is None:
                return False
            self.poner(total_minimo=min(a, b), total_maximo=max(a, b))
            self._simbolo(m[0])

        self.tomar(rf"\b(?:entre|de)\s+{NUMERO}\s+(?:y|a|hasta)\s+{NUMERO}(?=\s)", entre)
        self.tomar(rf"\bno\s+(?:mas\s+de|(?:super|pas|exced)[ea]n?(?:\s+de)?)\s+{NUMERO}(?=\s)", limite("total_maximo"))
        self.tomar(rf"\bno\s+menos\s+de\s+{NUMERO}(?=\s)", limite("total_minimo"))
        self.tomar(rf"\b(?:(?:mayor|superior)(?:es)?\s+(?:o igual(?:es)?\s+)?(?:a|de|que)|mas\s+(?:de|que)|(?:que\s+)?(?:super|pas|exced)[ea]n?(?:\s+de)?|desde|minimo|a partir de)\s+{NUMERO}(?=\s)", limite("total_minimo"))
        self.tomar(rf"\b(?:(?:menor|inferior)(?:es)?\s+(?:o igual(?:es)?\s+)?(?:a|de|que)|menos\s+(?:de|que)|hasta|maximo)\s+{NUMERO}(?=\s)", limite("total_maximo"))

    def _simbolo(self, texto: str) -> None:
        if "s/" in texto:
            self.poner(moneda="PEN")
        elif "$" in texto:
            self.poner(moneda="USD")

    def moneda(self) -> None:
        vistas = set()
        self.tomar(r"\b(?:ambas|las dos|cualquier) monedas?\b", lambda m: vistas.update({"USD", "PEN"}))
        self.tomar(r"\bmoneda extranjera\b", lambda m: vistas.add("USD"))
        self.tomar(r"\bmoneda nacional\b", lambda m: vistas.add("PEN"))
        self.tomar(r"\b(?:dolar(?:es)?(?: americanos)?|usd)\b|us\$", lambda m: vistas.add("USD"))
        self.tomar(r"\b(?:nuevos )?sol(?:es)?\b|\bpen\b|s/\.?", lambda m: vistas.add("PEN"))
        if vistas:
            self.poner(moneda=vistas.pop() if len(vistas) == 1 else None)

    def detraccion(self) -> None:
        self.tomar(r"\bcon (?:y|o) sin detraccion(?:es)?\b", lambda m: self.poner(con_detraccion=None))
        self.tomar(r"\b(?:sin|no (?:tienen?|llevan?)) detraccion(?:es)?\b", lambda m: self.poner(con_detraccion=False))
        self.tomar(r"\bdetraccion(?:es)?\b", lambda m: self.poner(con_detraccion=True))

    def agrupar(self) -> None:
        self.tomar(r"\b(?:agrupad\w+ )?por (?:cada )?(?:proveedor|empresa)(?:es)?\b", lambda m: self.poner(agrupar_por_proveedor=True))

    def pagos(self) -> None:
        """Si está cancelada, es decir, pagada. Las fechas de la pregunta siguen siendo de emisión."""
        vistos = set()
        self.tomar(r"\bvencid[oa]s?\b", lambda m: setattr(self, "vencidas", True))
        self.tomar(r"\bfechas? de pago\b", lambda m: setattr(self, "fecha_pago", True))
        self.tomar(r"\b(?:(?:estado|estatus) de pago|estatus)\b", lambda m: None)
        self.tomar(SIN_CANCELAR, lambda m: vistos.add(False))
        self.tomar(CANCELADAS, lambda m: vistos.add(True))
        if vistos:
            self.poner(cancelada=vistos.pop() if len(vistos) == 1 else None)

    def aviso(self) -> str | None:
        if self.vencidas:
            return AVISO_VENCIDAS
        con_fechas = {"desde", "hasta"} & self.cambios.keys()
        return AVISO_EMISION if con_fechas and (self.fecha_pago or self.cambios.get("cancelada")) else None

    def proveedor(self, proveedores: list[dict], vocabulario: set[str]) -> None:
        self.tomar(r"\b(\d{11})\b", lambda m: self.poner(proveedor=m[1]))
        if "proveedor" in self.cambios:
            return
        palabras: dict[str, set[str]] = {}
        for p in proveedores:
            nombres = [plano(n) for n in (p["nombre_corto"], p["razon_legal"]) if n]
            for nombre in nombres:
                if f" {nombre} " in re.sub(r"[?!¿¡,;|]", " ", self.texto):
                    self.tomar(re.escape(nombre), lambda m, r=p["ruc"]: self.poner(proveedor=r))
                    return
            for palabra in {w for n in nombres for w in re.findall(r"\w{4,}", n)} - GENERICAS - RELLENO:
                palabras.setdefault(palabra, set()).add(p["ruc"])
        hallados = [w for w in re.findall(r"\w+", self.texto) if len(palabras.get(w, ())) == 1 and w not in vocabulario]
        rucs = {ruc for w in hallados for ruc in palabras[w]}
        if len(rucs) == 1:
            self.poner(proveedor=rucs.pop())
            self.tomar(rf"\b(?:{'|'.join(map(re.escape, hallados))})\b", lambda m: None)

    def concepto(self, conceptos: list[str]) -> None:
        self.tomar(r"\b(?:concepto|sobre|digan?|contengan?|mencionen?)?\s*[\"“«']([^\"”»']{2,100})[\"”»']", lambda m: self.poner(texto_concepto=m[1].strip()))
        resto = self.sobrante()
        if resto and "texto_concepto" not in self.cambios:
            resto = re.sub(r"^(?:concepto|sobre|relacionad[oa]s con)\s+", "", resto)
            # También en singular: "reparaciones" encuentra "reparación".
            if forma := forma_en(resto, conceptos):
                self.poner(texto_concepto=forma)
                self.texto = ""

    def sobrante(self) -> str:
        """Lo no reconocido, sin el relleno de los extremos."""
        partes = []
        for parte in self.texto.split("|"):
            palabras = re.findall(r"[\w$%&/°.-]*\w[\w$%&/°.-]*", parte)
            while palabras and palabras[0] in RELLENO:
                palabras.pop(0)
            while palabras and palabras[-1].rstrip(".") in RELLENO:
                palabras.pop()
            partes.append(" ".join(palabras))
        return " ".join(p for p in partes if p)


def interpretar(texto: str, hoy: date, proveedores: list[dict], conceptos: list[str], anteriores: Filtros | None = None) -> Interpretacion:
    vocabulario = {w for c in conceptos for w in re.findall(r"\w+", plano(c))}
    nombres = {w for p in proveedores for n in (p["nombre_corto"], p["razon_legal"]) if n for w in re.findall(r"\w+", plano(n))}
    correctas = {w: w for w in (*CLAVE, *vocabulario, *nombres) if len(w) >= 5 and w.isalpha()} | {m: i for m, i in MESES.items() if len(m) >= 5}
    texto, correcciones = corregir(texto, correctas, RELLENO | OTRAS | CIFRAS.keys())
    r = _Lector(texto, hoy)
    seguimiento = anteriores is not None and SEGUIMIENTO.match(r.texto.strip(" ¿¡")) is not None
    if seguimiento:
        r.texto = f" {SEGUIMIENTO.sub('', r.texto.strip(' ¿¡'))} "
    r.pagos()
    r.numero()
    r.agrupar()
    r.proveedor(proveedores, vocabulario)
    r.fechas()
    r.montos()
    r.anio_suelto()
    r.moneda()
    r.detraccion()
    r.concepto(conceptos)
    base = anteriores if seguimiento else Filtros()
    return Interpretacion(replace(base, **r.cambios), r.cambios, r.sobrante(), r.aviso(), seguimiento, texto, correcciones)
