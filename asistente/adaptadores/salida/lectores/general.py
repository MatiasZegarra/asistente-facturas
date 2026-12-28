"""Lee facturas en PDF de diseño desconocido, buscando las etiquetas habituales en el Perú.

No adivina: si un dato falta o admite dos lecturas, la factura va a revisión.
"""
import re
from datetime import date
from decimal import Decimal

from ....dominio.texto import plano
from ....dominio.factura import DocumentoInvalido, Factura
from ....dominio.validacion import TOLERANCIA

DINERO = re.compile(r"(?<![\d.,])(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}(?!\d|,\d|\.\d|\s*%)")
IMPORTE = re.compile(r"\bop(?:eracion(?:es)?)?\.?\s*(?:gravad|exonerad|inafect)\w*|\bgravad[ao]s?\b|\bvalor (?:de )?venta\b|\bsub\s*-?\s*total\b|\bbase imponible\b")
IGV = re.compile(r"\bi\.?\s?g\.?\s?v\b\.?")
TOTAL = re.compile(r"\bimporte total\b|\btotal a pagar\b|\bmonto total\b|(?<!sub )(?<!sub-)\btotal\s*(?=:|us\$|s/|\$|\d|$)")
RECEPTOR = re.compile(r"\bsenor(?:es)?\b|\bcliente\b|\badquir[ie]+nte\b|\breceptor\b|\bfacturar a\b")
OTRO_DOCUMENTO = re.compile(r"guia|relacionad|referencia|orden|modifica|anticipo")
MONEDAS = {"PEN": re.compile(r"\bsol(?:es)?\b|\bs/|\bpen\b"), "USD": re.compile(r"\bdolar(?:es)?\b|\busd\b|\$"), "EUR": re.compile(r"\beuros?\b|\beur\b|€")}
MESES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
FECHA = re.compile(rf"\b(\d{{1,2}})[/.-](\d{{1,2}})[/.-](\d{{4}})\b|\b(\d{{4}})-(\d{{2}})-(\d{{2}})\b|\b(\d{{1,2}}) de ({'|'.join(MESES)}|setiembre) del? (\d{{4}})\b")
EMISION = re.compile(r"\b(?:fecha|fec\.?|f\.)\s*(?:y\s+hora\s+)?(?:de\s+)?emision\b")
EMISION_SOLA = re.compile(r"(?<!de )\bemision(?=\s*:)")  # solo si no hay otra etiqueta más clara
COLUMNA_FECHA = re.compile(r"\bfecha\b|\bfec\b|\bf\.")
TITULO_FECHA = re.compile(r"\bfecha\b|\bfec\b|\bf\.|\bemision\s*:|\bvenc")
SOCIEDAD = re.compile(r"\b(?:s\.\s?a\.\s?c\.?|s\.\s?a\.\s?a\.?|s\.\s?a\.?|sac|saa|sa|e\.\s?i\.\s?r\.\s?l\.?|eirl|s\.\s?r\.\s?l\.?(?:\s?tda\.?)?|srl)(?!\w)")
RECEPTOR_NOMBRE = re.compile(r"(?:\bsenor(?:es)?(?:\s?\(es\))?(?:\s?/\s?razon social)?|\bcliente(?:\s?/\s?razon social)?|\badquir[ie]+nte|\breceptor|\bfacturar a)\s*:\s*")
NOMBRE_RAZON = re.compile(r"\bnombre\s?/\s?razon social\s*:\s*")  # menos claro: también puede ser el proveedor
NO_RECEPTOR = re.compile(r"(?:servicio al|atencion al|codigo(?: del?)?|cod\.|\bn(?:ro|um|umero)?\b\s*[.°º]?(?:\s*del?)?)\s*$")
# Otro dato en el mismo renglón, a la derecha del nombre.
OTRO_DATO = re.compile(
    r"(?:^|\s+)(?:(?:codigo|cod\.)(?: del?)?(?: cliente)?|emision|(?:fecha|fec\.?|f\.)(?: \w+){0,4}|moneda|tipo de \w+|direccion(?: \w+)?|vencimiento"
    r"|guia(?: de remision)?|orden de \w+|forma de pago|condicion(?:es)?(?: de \w+)?|telefono|telf?\.?|doc(?:umento)?\.?(?: de identidad)?"
    r"|(?:(?:dni|doc\.?)\s*/\s*)?r\.?\s?u\.?\s?c\.?)\s*:"
    r"|(?:^|\s+)\(?(?:(?:(?:dni|doc\.?)\s*/\s*)?r\.?\s?u\.?\s?c\.?\s*(?:n\S{0,2})?\s*[:-]?\s*)?\b[12]\d{10}\b"
)
DISTRITOS = (
    "ancon|ate|barranco|brena|carabayllo|chaclacayo|chorrillos|cieneguilla|comas|el agustino|independencia|jesus maria|la molina|la victoria|lince"
    "|los olivos|lurigancho|chosica|lurin|magdalena(?: del mar)?|miraflores|pachacamac|pueblo libre|puente piedra|rimac|san bartolo|san borja"
    "|san isidro|san juan de (?:lurigancho|miraflores)|san luis|san martin de porres|san miguel|santa anita|surco|santiago de surco|surquillo"
    "|villa el salvador|villa maria del triunfo|bellavista|la perla|la punta|ventanilla|lima|peru|callao|cercado(?: de lima)?"
)
NO_NOMBRE = re.compile(
    r"\d|:| - |\b(?:factura|electronica|ruc|agente|retencion|percepcion|direccion|domicilio|sucursal|av|calle|jr|urb|telefono|pagina|original|copia|nro)\b|r\.u\.c|^(?:(?:"
    + DISTRITOS + r")\b\s*)+$"
)
PREFIJO = re.compile(r"^(?:\d+(?:\.\d+)?\s+|(?:und|uni|unid|unidad(?:es)?|niu|zz)\b\.?\s*)+", re.IGNORECASE)
COLA = re.compile(r"(?:[\s|]*(?:us\$|s/\.?|\$)?\s*(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2,})+[\s|]*$", re.IGNORECASE)


class _Lector:
    def __init__(self, texto: str):
        self.originales = [" ".join(l.split()) for l in texto.splitlines() if l.strip()]
        self.lineas = [plano(l) for l in self.originales]
        self.receptor = next((i for i, l in enumerate(self.lineas) if RECEPTOR.search(l)), None)

    def _siguiente(self, i: int) -> str:
        return self.lineas[i + 1] if i + 1 < len(self.lineas) else ""

    def numero(self) -> tuple[str, int] | None:
        """Número de la factura y su línea."""
        hallados: dict[str, int] = {}
        for i, linea in enumerate(self.lineas):
            if not OTRO_DOCUMENTO.search(linea):
                for serie, correlativo in re.findall(r"\b([fe][a-z0-9]{3})\s*[-–]\s*(?:n[°ºo.]*\s*)?(\d{1,8})\b", linea):
                    hallados.setdefault(f"{serie}-{correlativo}".upper(), i)
        if len(hallados) > 1:
            titulos = [i for i, l in enumerate(self.lineas) if re.search(r"factura .*electronica", l)]
            hallados = {n: i for n, i in hallados.items() if any(abs(i - t) <= 3 for t in titulos)}
        return next(iter(hallados.items())) if len(hallados) == 1 else None

    def ruc(self, linea_numero: int) -> str | None:
        """El del emisor: no está junto al cliente y es el más cercano al número."""
        cerca: dict[str, int] = {}
        for i, linea in enumerate(self.lineas):
            if self.receptor is not None and self.receptor <= i <= self.receptor + 4:
                continue
            for ruc in re.findall(r"(?<!\d)[12]\d{10}(?!\d)", linea):
                cerca[ruc] = min(cerca.get(ruc, 9999), abs(i - linea_numero))
        orden = sorted(cerca.items(), key=lambda x: x[1])
        if not orden or (len(orden) > 1 and orden[0][1] == orden[1][1]):
            return None
        return orden[0][0]

    def _fecha_debajo(self, i: int, columna: int) -> re.Match | None:
        """Encabezados en una línea y valores hasta cuatro más abajo, en el mismo orden."""
        antes = len(COLUMNA_FECHA.findall(self.lineas[i][:columna]))
        titulos = len(COLUMNA_FECHA.findall(self.lineas[i]))
        for salto, linea in enumerate(self.lineas[i + 1 : i + 5], 1):
            abajo = list(FECHA.finditer(linea))
            if TITULO_FECHA.search(linea[: abajo[0].start()] if abajo else linea):
                return None  # lo que sigue es de otra fecha
            if abajo:
                # Más lejos solo se acepta si hay una fecha por cada título.
                return abajo[antes] if antes < len(abajo) and (salto == 1 or len(abajo) == titulos) else None
        return None

    def fecha(self) -> date | None:
        def leer(m) -> date | None:
            g = m.groups()
            try:
                if g[0]:
                    return date(int(g[2]), int(g[1]), int(g[0]))
                if g[3]:
                    return date(int(g[3]), int(g[4]), int(g[5]))
                return date(int(g[8]), MESES.index(g[7].replace("setiembre", "septiembre")) + 1, int(g[6]))
            except ValueError:
                return None

        for patron in (EMISION, EMISION_SOLA):
            halladas = set()
            for i, linea in enumerate(self.lineas):
                for etiqueta in patron.finditer(linea):
                    if patron is EMISION_SOLA and OTRO_DOCUMENTO.search(linea[: etiqueta.start()]):
                        continue  # es la de una guía u otro documento
                    if m := FECHA.search(linea, etiqueta.end()) or self._fecha_debajo(i, etiqueta.start()):
                        halladas.add(leer(m))
            if halladas:
                return halladas.pop() if len(halladas) == 1 else None
        return None

    def _candidatos(self, etiqueta: re.Pattern) -> set[Decimal]:
        valores = set()
        for i, linea in enumerate(self.lineas):
            if "gratuit" in linea:
                continue
            for m in etiqueta.finditer(linea):
                hallado = DINERO.search(linea, m.end())
                textos = [hallado[0]] if hallado else DINERO.findall(self._siguiente(i))
                valores |= {Decimal(t.replace(",", "")) for t in textos}
        return valores

    def montos(self) -> tuple[Decimal, Decimal, Decimal] | None:
        igvs, totales = self._candidatos(IGV), self._candidatos(TOTAL)
        cuadran = {
            (importe, igv, total)
            for importe in self._candidatos(IMPORTE) for igv in igvs for total in totales
            if total > 0 and igv < importe and abs(importe + igv - total) <= TOLERANCIA
        }
        return cuadran.pop() if len(cuadran) == 1 else None

    def moneda(self) -> str | None:
        """Solo mira donde se indica la moneda; el pie suele listar cuentas en soles y dólares."""
        def en(texto: str) -> set[str]:
            return {codigo for codigo, patron in MONEDAS.items() if patron.search(texto)}

        halladas: set[str] = set()
        for i, linea in enumerate(self.lineas):
            if m := re.search(r"\bmoneda\b|^son\b", linea):
                halladas |= en(linea[m.end():]) or en(self._siguiente(i))
            elif TOTAL.search(linea) and "detraccion" not in linea:
                halladas |= en(linea)
        return halladas.pop() if len(halladas) == 1 else None

    def detraccion(self) -> Decimal | None:
        """0 si no se menciona; None si se menciona y el porcentaje no está claro."""
        texto = "\n".join(self.lineas)
        if not re.search(r"detracci|\bspot\b|pago de obligaciones", texto):
            return Decimal(0)
        numero = r"(?<![\d.,])(\d{1,2}(?:\.\d{1,2})?)"
        # Todos los de las líneas que la mencionan: si hay dos distintos, no se elige.
        hallados = [v for l in self.lineas if re.search(r"detracci|\bspot\b", l) for v in re.findall(rf"{numero}\s*%", l)]
        hallados += re.findall(rf"(?:porcentaje|tasa)[^\n\d]{{0,30}}{numero}(?![\d.,])", texto)
        # «% Detracción: 12.00», pero no el monto de «12% Detracción 14.16».
        hallados += re.findall(rf"(?:^|[^\d\s])[^\S\n]*%\s*(?:de\s+)?detracci\w*\W{{0,3}}{numero}(?![\d.,])", texto, re.MULTILINE)
        hallados = {Decimal(v).normalize() for v in hallados}
        if len(hallados) == 1 and 0 < (pct := hallados.pop()) <= 15:
            return pct / 100
        return None

    def retencion(self) -> bool:
        """Ser «agente de retención» es un dato de la empresa, no una retención en esta factura."""
        return any("retencion" in re.sub(r"agentes?\s+de\s+retencion", "", l) for l in self.lineas)

    def razon_legal(self, ruc: str) -> str:
        for original, linea in list(zip(self.originales, self.lineas))[: self.receptor]:
            if m := SOCIEDAD.search(linea):
                nombre = re.sub(r"^(?:raz[oó]n social|emisor)\s*:\s*", "", original[: m.end()], flags=re.IGNORECASE).strip()
                if len(nombre) - (m.end() - m.start()) > 2:
                    return nombre
        # Bancos y personas no llevan S.A. ni S.A.C.: vale el único nombre en mayúsculas junto al RUC o al título.
        titulos = [i for i, l in enumerate(self.lineas) if ruc in l or re.search(r"factura .*electronica", l)]
        fin = len(self.lineas) if self.receptor is None else self.receptor
        cerca = {i for t in titulos for i in range(max(0, t - 2), min(fin, t + 3))}
        candidatos = [
            i for i in cerca if self.originales[i].isupper() and " " in self.originales[i] and not NO_NOMBRE.search(self.lineas[i])
        ]
        if len({self.originales[i] for i in candidatos}) == 1 and any(abs(i - t) == 1 for i in candidatos for t in titulos):
            return self.originales[candidatos[0]]
        return f"Proveedor con RUC {ruc}"  # se puede cambiar con el nombre corto

    def nombre_receptor(self) -> str:
        """A quién se emite, o vacío. No impide leer la factura."""
        for i, linea, m in ((i, l, m) for p in (RECEPTOR_NOMBRE, NOMBRE_RAZON) for i, l in enumerate(self.lineas) for m in p.finditer(l)):
            if NO_RECEPTOR.search(linea[: m.start()]) or (m.re is NOMBRE_RAZON and self.receptor is not None and i < self.receptor):
                continue
            original, desde = self.originales[i], m.end()
            if desde >= len(linea) and i + 1 < len(self.lineas) and ":" not in self.lineas[i + 1]:
                original, linea, desde = self.originales[i + 1], self.lineas[i + 1], 0
            corte = OTRO_DATO.search(linea[desde:])
            nombre = original[desde : desde + corte.start() if corte else None].strip(" -|")
            if re.search(r"[^\W\d_]{2}", nombre):
                return nombre
        return ""

    def conceptos(self) -> tuple[str, ...]:
        inicio = next((i for i, l in enumerate(self.lineas) if re.search(r"\bdescripcion\b|\bdetalle\b|\bconcepto\b", l)), None)
        hallados: list[str] = []
        pendiente = ""
        for original, linea in list(zip(self.originales, self.lineas))[inicio + 1 :] if inicio is not None else ():
            if re.search(r"^son\b", linea) or any(p.search(linea) for p in (IMPORTE, IGV, TOTAL)):
                break
            con_monto = COLA.search(original)
            limpio = PREFIJO.sub("", COLA.sub("", original)).strip(" |-")
            if con_monto:
                if texto := f"{pendiente} {limpio}".strip():
                    hallados.append(texto)
                pendiente = ""
            elif hallados:
                hallados[-1] += f" {limpio}"
            else:
                pendiente = f"{pendiente} {limpio}".strip()
        return tuple(hallados) or ("(Concepto no leído del PDF)",)


def leer_receptor(texto: str) -> str:
    return _Lector(texto).nombre_receptor()


def leer_general(texto: str) -> Factura:
    r = _Lector(texto)
    if not any("factura" in l for l in r.lineas):
        raise DocumentoInvalido("No encontré su XML y el PDF no parece una factura.")
    numero = r.numero()
    datos = {
        "el número": numero, "el RUC del proveedor": r.ruc(numero[1]) if numero else None, "la fecha de emisión": r.fecha(),
        "la moneda": r.moneda(), "los montos (importe + IGV = total)": r.montos(), "el porcentaje de detracción": r.detraccion(),
    }
    if faltan := [nombre for nombre, valor in datos.items() if valor is None]:
        raise DocumentoInvalido(f"No encontré su XML y en el PDF no pude leer con seguridad: {', '.join(faltan)}.")
    _, ruc, fecha, moneda, (importe, igv, total), pct = datos.values()
    letras = lambda nombre: re.sub(r"\W", "", plano(nombre))  # «S.A.C.» y «SAC» son lo mismo
    razon_legal, receptor = r.razon_legal(ruc), r.nombre_receptor()
    return Factura(
        ruc=ruc, razon_legal=razon_legal, numero=numero[0], fecha=fecha, moneda=moneda, importe=importe, igv=igv,
        total=total, pct_detraccion=pct, conceptos=r.conceptos(), origen="PDF", retencion=r.retencion(),
        receptor=receptor if letras(receptor) != letras(razon_legal) else "",
    )
