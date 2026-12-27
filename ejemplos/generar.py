"""Genera facturas ficticias (XML UBL 2.1 y PDF). Ninguna empresa ni RUC es real.

Uso: python -m ejemplos.generar
"""
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from xml.sax.saxutils import escape

CENTIMO = Decimal("0.01")
TIPO_CAMBIO = Decimal("3.50")
RECEPTOR = ("20999999991", "EMPRESA RECEPTORA FICTICIA S.A.C.")
PROVEEDORES = {
    "redes": ("20000000001", "ANDINA DE REDES Y SERVICIOS S.A.C."),
    "limpieza": ("20000000002", "SERVICIOS DE LIMPIEZA DEL NORTE S.A.C."),
    "taller": ("20000000003", "MANTENIMIENTO VEGA E.I.R.L."),
    "papelera": ("20000000004", "DISTRIBUIDORA PAPELERA DEL SUR S.A."),
    "luz": ("20000000005", "INSTALACIONES LUZ CLARA & HIJOS S.A.C."),
}
NS = {
    "Invoice": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "CreditNote": "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2",
}


def redondear(valor: Decimal) -> Decimal:
    return valor.quantize(CENTIMO, ROUND_HALF_UP)


@dataclass(frozen=True)
class Ficticia:
    proveedor: str
    numero: str
    fecha: str
    moneda: str
    lineas: tuple[tuple[str, str], ...]  # (descripción, valor sin IGV)
    pct_detraccion: str | None = None  # como aparece en el XML: "0.12" o "12.00"
    igv: str | None = None  # para forzar un IGV distinto de 18 %
    total: str | None = None  # para forzar un total que no cuadra
    retencion: bool = False
    raiz: str = "Invoice"

    @property
    def ruc(self) -> str:
        return PROVEEDORES[self.proveedor][0]

    @property
    def importe(self) -> Decimal:
        return sum((Decimal(v) for _, v in self.lineas), Decimal(0))

    @property
    def monto_igv(self) -> Decimal:
        return Decimal(self.igv) if self.igv is not None else redondear(self.importe * Decimal("0.18"))

    @property
    def monto_total(self) -> Decimal:
        return Decimal(self.total) if self.total is not None else self.importe + self.monto_igv


def _parte(etiqueta: str, ruc: str, nombre: str) -> str:
    return (
        f"<cac:{etiqueta}><cac:Party><cac:PartyIdentification>"
        f'<cbc:ID schemeID="6">{ruc}</cbc:ID></cac:PartyIdentification>'
        f"<cac:PartyLegalEntity><cbc:RegistrationName>{escape(nombre)}</cbc:RegistrationName>"
        f"</cac:PartyLegalEntity></cac:Party></cac:{etiqueta}>"
    )


def xml(f: Ficticia) -> bytes:
    m = f.moneda
    detraccion = ""
    if f.pct_detraccion is not None:
        pct = Decimal(f.pct_detraccion)
        fraccion = pct / 100 if pct >= 1 else pct
        soles = f.monto_total * fraccion * (TIPO_CAMBIO if m != "PEN" else 1)
        detraccion = (
            "<cac:PaymentMeans><cbc:ID>Detraccion</cbc:ID>"
            "<cbc:PaymentMeansCode>001</cbc:PaymentMeansCode></cac:PaymentMeans>"
            "<cac:PaymentTerms><cbc:ID>Detraccion</cbc:ID><cbc:PaymentMeansID>037</cbc:PaymentMeansID>"
            f"<cbc:PaymentPercent>{f.pct_detraccion}</cbc:PaymentPercent>"
            f'<cbc:Amount currencyID="PEN">{soles.quantize(Decimal(1), ROUND_HALF_UP)}</cbc:Amount></cac:PaymentTerms>'
        )
    retencion = ""
    if f.retencion:
        retencion = (
            "<cac:AllowanceCharge><cbc:ChargeIndicator>false</cbc:ChargeIndicator>"
            "<cbc:AllowanceChargeReasonCode>62</cbc:AllowanceChargeReasonCode>"
            f'<cbc:Amount currencyID="{m}">{redondear(f.monto_total * Decimal("0.03"))}</cbc:Amount></cac:AllowanceCharge>'
        )
    linea, cantidad = ("InvoiceLine", "InvoicedQuantity") if f.raiz == "Invoice" else ("CreditNoteLine", "CreditedQuantity")
    lineas = "".join(
        f'<cac:{linea}><cbc:ID>{i}</cbc:ID><cbc:{cantidad} unitCode="ZZ">1</cbc:{cantidad}>'
        f'<cbc:LineExtensionAmount currencyID="{m}">{v}</cbc:LineExtensionAmount>'
        f"<cac:Item><cbc:Description>{escape(d)}</cbc:Description></cac:Item></cac:{linea}>"
        for i, (d, v) in enumerate(f.lineas, 1)
    )
    tipo = "<cbc:InvoiceTypeCode>01</cbc:InvoiceTypeCode>" if f.raiz == "Invoice" else ""
    texto = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<{f.raiz} xmlns="{NS[f.raiz]}" '
        'xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" '
        'xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">'
        f"<cbc:UBLVersionID>2.1</cbc:UBLVersionID><cbc:ID>{f.numero}</cbc:ID>"
        f"<cbc:IssueDate>{f.fecha}</cbc:IssueDate>{tipo}"
        f"<cbc:DocumentCurrencyCode>{m}</cbc:DocumentCurrencyCode>"
        + _parte("AccountingSupplierParty", *PROVEEDORES[f.proveedor])
        + _parte("AccountingCustomerParty", *RECEPTOR)
        + detraccion
        + "<cac:PaymentTerms><cbc:ID>FormaPago</cbc:ID><cbc:PaymentMeansID>Contado</cbc:PaymentMeansID></cac:PaymentTerms>"
        + retencion
        + f'<cac:TaxTotal><cbc:TaxAmount currencyID="{m}">{f.monto_igv}</cbc:TaxAmount></cac:TaxTotal>'
        f'<cac:LegalMonetaryTotal><cbc:LineExtensionAmount currencyID="{m}">{f.importe}</cbc:LineExtensionAmount>'
        f'<cbc:PayableAmount currencyID="{m}">{f.monto_total}</cbc:PayableAmount></cac:LegalMonetaryTotal>'
        f"{lineas}</{f.raiz}>\n"
    )
    return texto.encode("utf-8")


def _filas(f: Ficticia, diseno: str) -> list:
    """Diseños para probar el lector general. Una fila es un texto o varias columnas (x, texto)."""
    ruc, nombre = PROVEEDORES[f.proveedor]
    simbolo, moneda = ("US$", "DÓLARES AMERICANOS") if f.moneda == "USD" else ("S/", "SOLES")
    a, m, d = f.fecha.split("-")
    v = lambda x: f"{Decimal(x):,.2f}"
    pct = Decimal(f.pct_detraccion or 0)
    pct = pct if pct >= 1 else pct * 100
    if diseno == "etiquetas":
        return [
            nombre, "Av. Ficticia 123 - Lima", "FACTURA ELECTRONICA", f"RUC: {ruc}", f"{f.numero}",
            f"Fecha de Vencimiento : 30/12/{a}", f"Fecha de Emisión : {d}/{m}/{a}", f"Señor(es) : {RECEPTOR[1]}",
            f"RUC : {RECEPTOR[0]}", f"Tipo de Moneda : {moneda}", "Cantidad Unidad Medida Descripción Valor Unitario ICBPER",
            *[f"1.00 UNIDAD {t} {v(x)} 0.00" for t, x in f.lineas], "Valor de Venta de Operaciones Gratuitas : S/ 0.00",
            f"Sub Total Ventas : {simbolo} {v(f.importe)}", f"Descuentos : {simbolo} 0.00", f"Valor Venta : {simbolo} {v(f.importe)}",
            f"IGV : {simbolo} {v(f.monto_igv)}", f"Otros Cargos : {simbolo} 0.00", f"Importe Total : {simbolo} {v(f.monto_total)}",
            *(["Operación sujeta al Sistema de Pago de Obligaciones Tributarias", f"Porcentaje de detracción: {pct:.2f}",
               "Monto detracción: S/ 100.00"] if pct else []),
        ]
    if diseno == "columnas":
        return [
            [(50, nombre), (380, f"R.U.C. {ruc}")], [(50, "AGENTE DE RETENCIÓN"), (380, "FACTURA ELECTRÓNICA")],
            [(50, "Calle Inventada 45"), (380, f"N° {f.numero.replace('-', ' - ')}")], "",
            [(50, f"Cliente: {RECEPTOR[1]}"), (380, f"RUC: {RECEPTOR[0]}")],
            [(50, "Fecha Emisión"), (180, "Fecha Vencimiento"), (320, "Moneda"), (450, "Guía de remisión")],
            [(50, f"{d}/{m}/{a}"), (180, f"30/12/{a}"), (320, moneda), (450, "T001-88")],
            [(50, "CANT"), (100, "DESCRIPCIÓN"), (380, "P. UNIT"), (460, "VALOR VENTA")],
            *[[(50, "1"), (100, t), (380, v(x)), (460, v(x))] for t, x in f.lineas],
            [(330, "OP. GRAVADA"), (440, simbolo), (480, v(f.importe))], [(330, "OP. EXONERADA"), (440, simbolo), (480, "0.00")],
            [(330, "I.G.V. 18.00%"), (440, simbolo), (480, v(f.monto_igv))], [(330, "TOTAL A PAGAR"), (440, simbolo), (480, v(f.monto_total))],
            f"SON: CANTIDAD EN LETRAS CON 00/100 {moneda}",
            *([f"Operación sujeta a detracción del {pct.normalize():f}% - Cta. Banco de la Nación 00-000-000000"] if pct else []),
            "Cta. Cte. Soles 000-1 / Cta. Cte. Dólares 000-2",
        ]
    mes = "enero febrero marzo abril mayo junio julio agosto setiembre octubre noviembre diciembre".split()[int(m) - 1]
    return [  # "carta"
        f"FACTURA DE VENTA ELECTRÓNICA {f.numero}", f"Razón social: {nombre}", f"RUC {ruc}", f"Fecha de emisión: {int(d)} de {mes} de {a}",
        f"Facturar a: {RECEPTOR[1]}", f"RUC {RECEPTOR[0]}", "Orden de compra F999-123", "Detalle Importe",
        *[f"{t} {simbolo} {v(x)}" for t, x in f.lineas], f"Base imponible {simbolo} {v(f.importe)}  IGV (18%) {simbolo} {v(f.monto_igv)}",
        f"Total {simbolo} {v(f.monto_total)}", *([f"Afecto a SPOT. Tasa {pct.normalize():f}%"] if pct else []),
    ]


def _con_tabla(c, f: Ficticia, diseno: str) -> None:
    """Diseños con la tabla dibujada con líneas. La descripción ocupa dos renglones.

    apilada: títulos de la tabla en tres renglones y las fechas tres líneas debajo de sus títulos.
    sin_titulo: la columna de la descripción no se llama así y la fecha dice solo «EMISIÓN:».
    centrada: los montos van a media altura de la descripción y el % de detracción va delante.
    """
    ruc, nombre = PROVEEDORES[f.proveedor]
    simbolo, moneda = ("US$", "DOLARES") if f.moneda == "USD" else ("S/", "SOLES")
    a, m, d = f.fecha.split("-")
    v = lambda x: f"{Decimal(x):,.2f}"
    pct = Decimal(f.pct_detraccion or 0)
    pct = pct if pct >= 1 else pct * 100

    def poner(y: float, *textos: tuple[float, str]) -> None:
        for x, texto in textos:
            c.drawString(x, 842 - y, texto)

    def totales(y: float, x: float, etiquetas: tuple[str, str, str]) -> None:
        for i, (etiqueta, monto) in enumerate(zip(etiquetas, (f.importe, f.monto_igv, f.monto_total))):
            poner(y + 12 * i, (x, etiqueta), (490, simbolo), (520, v(monto)))

    c.setFont("Helvetica", 7)
    serie, correlativo = f.numero.split("-")
    if diseno == "apilada":
        poner(40, (30, f"R.U.C. {ruc}"))
        poner(52, (30, nombre))
        poner(64, (30, "Calle Inventada 45"), (420, "FACTURA ELECTRONICA"))
        poner(76, (420, f"{serie} - {correlativo.zfill(8)}"))
        poner(100, (30, f"CLIENTE : {RECEPTOR[1]}"))
        poner(112, (30, f"REG. FISCAL : RUC {RECEPTOR[0]}"), (300, f"TIPO DE MONEDA : {moneda}"))
        poner(150, (30, "Pedido"), (140, "Fecha Entrega"), (230, "Tipo Venta"), (300, "Vence"), (420, "Fecha de Emisión"))
        poner(160, (30, "N° Interno"))
        poner(170, (70, "P 0000000001"), (320, "C 0000000002"))
        poner(180, (140, f"01/01/{a}"), (230, "Crédito"), (425, f"{d}/{m}/{a}"))
        columnas, arriba, alto = (28, 68, 234, 300, 380, 460, 570), 225, 200
        poner(232, (242, "Cantidad/"), (310, "Sub Total"), (390, "Valor"), (470, "Precio de"))
        poner(236, (35, "Código"), (112, "Descripción del Producto"))
        poner(240, (245, "Unidad"), (310, "a Cliente"), (390, "Unit."), (470, "Vta. Total"))
        x_texto, y, pie = 71, 252, 440
        desfase = 2
    elif diseno == "sin_titulo":
        poner(40, (400, f"RUC N°:{ruc}"))
        poner(52, (400, "FACTURA ELECTRÓNICA"))
        poner(64, (400, f"N° {serie}-{correlativo.zfill(8)}"))
        poner(76, (30, nombre))
        poner(110, (30, f"SEÑOR(ES): {RECEPTOR[1]}"), (400, f"EMISIÓN: {d}-{m}-{a}"))
        poner(122, (30, f"RUC: {RECEPTOR[0]}"), (400, f"VENCIMIENTO: 30-12-{a}"))
        poner(134, (30, f"MONEDA: {moneda}"))
        columnas, arriba, alto = (25, 65, 380, 440, 510, 570), 225, 60 + 30 * len(f.lineas)
        poner(236, (33, "CÓDIGO"), (200, "VALOR"), (390, "CANT."), (450, "IMPORTE"), (520, "DSCTO."))
        x_texto, y, pie = 70, 252, 300 + 30 * len(f.lineas)
        desfase = 0
    else:
        poner(40, (400, f"R.U.C. {ruc}"))
        poner(52, (400, "FACTURA"))
        poner(64, (400, "ELECTRÓNICA"))
        poner(76, (400, f"{serie}-{correlativo.zfill(8)}"))
        poner(88, (30, nombre))
        poner(110, (30, f"Señor/Razón Social: {RECEPTOR[1]}"), (400, f"RUC: {RECEPTOR[0]}"))
        poner(122, (30, "Dirección: Calle Inventada 45"), (400, f"Fecha Emisión: {d}/{m}/{a} 10:20:30"))
        poner(134, (30, f"Moneda: {moneda}"))
        columnas, arriba, alto = (20, 43, 91, 272, 340, 440, 575), 225, 40 + 30 * len(f.lineas)
        poner(236, (24, "Item"), (55, "Código"), (161, "Descripción"), (290, "Cantidad"), (350, "V. Unitario"), (460, "Valor Venta"))
        poner(245, (345, "(incluido al IGV)"))
        x_texto, y, pie = 93, 257, 275 + 30 * len(f.lineas)
        desfase = 4
    for x in columnas:
        c.line(x, 842 - arriba, x, 842 - arriba - alto)
    for i, (descripcion, valor) in enumerate(f.lineas, 1):
        primera, _, resto = descripcion.partition(" ")
        poner(y, (x_texto, primera))
        poner(y + 8, (x_texto, resto))
        poner(y + desfase, (30, str(i)), (columnas[3] + 8, "1.00"), (columnas[4] + 8, v(valor)))
        y += 30
    if diseno == "apilada":
        poner(pie - 12, (34, "Pag. 1 de 1"), (400, "OP. GRATUITAS"), (490, simbolo), (520, "0.00"))
    poner(pie, (30, f"SON: CANTIDAD EN LETRAS CON 00/100 {moneda}"))
    totales(pie + 12, 400, ("OP. GRAVADA", "I.G.V. 18.00%", "IMPORTE TOTAL"))
    if pct and diseno == "centrada":
        poner(pie + 60, (30, f"% Detracción: {pct:.2f}"), (150, f"Monto Detracción: {v(f.monto_total * pct / 100)}"))
        poner(pie + 72, (30, "OPERACION SUJETA AL SISTEMA DE PAGO DE OBLIGACIONES TRIBUTARIAS"))
    elif pct:
        poner(pie + 60, (30, f"Operación sujeta a detracción del {pct.normalize():f}%"))


def pdf(f: Ficticia, ruta: Path, diseno: str = "ejemplo") -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(ruta), pagesize=A4, invariant=1)
    if diseno in ("apilada", "sin_titulo", "centrada"):
        _con_tabla(c, f, diseno)
        c.save()
        return
    simbolo = {"USD": "US$", "PEN": "S/"}.get(f.moneda, f.moneda)
    dinero = lambda v: f"{simbolo} {v:,.2f}"
    dia = "-".join(reversed(f.fecha.split("-")))
    ruc, nombre = PROVEEDORES[f.proveedor]
    if diseno == "recibo":  # menciona una factura, pero no lo es
        filas = [
            "BANCO INVENTADO", "CONSTANCIA DE PAGO", f"Pago de la factura {f.numero}", f"Beneficiario: {nombre}", f"RUC {ruc}",
            f"Fecha: {dia}", f"Total {dinero(f.monto_total)}",
        ]
    elif diseno == "desconocido":
        filas = ["Resumen de consumo", f"Documento {f.numero}", f"A pagar {dinero(f.monto_total)}"]
    elif diseno in ("etiquetas", "columnas", "carta"):
        filas = _filas(f, diseno)
    elif diseno == "otro":  # como el de un proveedor cuyo diseño no se conoce
        filas = [
            "FACTURA DE VENTA ELECTRÓNICA", f"{nombre} - {ruc}", f"{f.numero.replace('-', ' - 0000')}",
            f"Cliente {RECEPTOR[1]} ({RECEPTOR[0]})", *[d for d, _ in f.lineas], f"A pagar {dinero(f.monto_total)}",
        ]
    else:
        filas = [
            nombre, f"RUC: {ruc}", "FACTURA ELECTRÓNICA", f"Nro. {f.numero}", "",
            f"SEÑOR(ES): {RECEPTOR[1]}", f"R.U.C.: {RECEPTOR[0]}", f"F. EMISIÓN: {dia}",
            f"MONEDA: {'DÓLARES AMERICANOS' if f.moneda == 'USD' else 'SOLES'}", "", "DESCRIPCIÓN / IMPORTE",
            *[f"{d} | {dinero(Decimal(v))}" for d, v in f.lineas], "",
            f"Total Gravado {dinero(f.importe)}", f"Total IGV 18% {dinero(f.monto_igv)}",
            f"Importe Total {dinero(f.monto_total)}",
        ]
        if f.pct_detraccion is not None:
            pct = Decimal(f.pct_detraccion)
            filas.append(f"OPERACIÓN SUJETA A DETRACCIÓN: {(pct if pct >= 1 else pct * 100).normalize():f}%")
    y = 800
    c.setFont("Helvetica", 10)
    for fila in filas:
        for x, texto in fila if isinstance(fila, list) else [(50, fila)]:
            c.drawString(x, y, texto)
        y -= 18
    c.save()


D = "0.12"
VALIDAS = (
    Ficticia("redes", "F001-0298", "2026-10-06", "USD", (("Servicio de internet, octubre 2026", "850.00"),), D),
    Ficticia("limpieza", "F002-1140", "2026-10-14", "PEN", (("Limpieza de oficinas, octubre 2026", "2400.00"),), "12.00"),
    Ficticia("papelera", "F001-0077", "2026-10-21", "PEN", (("Papel bond", "400.00"), ("Archivadores", "240.00"))),
    Ficticia("redes", "F001-0305", "2026-11-05", "USD", (("Servicio de internet, noviembre 2026", "850.00"),), D),
    Ficticia("redes", "F001-0306", "2026-11-05", "USD", (("Alquiler de equipos de red", "320.00"),), D),
    Ficticia("limpieza", "F002-1187", "2026-11-12", "PEN", (("Limpieza de oficinas, noviembre 2026", "2400.00"),), "12.00"),
    Ficticia("taller", "E001-45", "2026-11-18", "PEN", (("Reparación de aire acondicionado", "900.00"), ("Repuestos", "250.00")), D),
    Ficticia("papelera", "F001-0091", "2026-11-20", "USD", (("Tóner para impresoras", "275.00"),)),
    Ficticia("luz", "F003-0512", "2026-11-27", "USD", (("Cambio de luminarias del segundo piso", "1480.00"),), D),
    Ficticia("redes", "F001-0318", "2026-12-04", "USD", (("Servicio de internet, diciembre 2026", "850.00"),), D),
    Ficticia("limpieza", "F002-1223", "2026-12-11", "PEN", (("Limpieza de oficinas, diciembre 2026", "2400.00"),), "12.00"),
    Ficticia("papelera", "F001-0104", "2026-12-16", "PEN", (("Útiles de escritorio", "390.33"),)),
)
MONTO_NO_CUADRA = Ficticia("luz", "F003-0520", "2026-12-02", "PEN", (("Revisión de tablero", "500.00"),), total="600.00")
CON_RETENCION = Ficticia("taller", "E001-46", "2026-12-03", "PEN", (("Mantenimiento de bombas", "1000.00"),), retencion=True)
NOTA_CREDITO = Ficticia("papelera", "FC01-0003", "2026-12-05", "PEN", (("Devolución de papel", "100.00"),), raiz="CreditNote")
OTRA_MONEDA = Ficticia("redes", "F001-0320", "2026-12-07", "EUR", (("Licencia de software", "200.00"),))
SOLO_PDF = Ficticia("taller", "E001-47", "2026-12-09", "PEN", (("Mantenimiento de extintores", "780.00"),), D)

SOLO_PDF_GENERAL = Ficticia("luz", "F003-0533", "2026-12-14", "USD", (("Instalación de tomacorrientes", "640.00"),), D)


def escribir(carpeta: Path) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    nombre = lambda f: f"{f.ruc}-{f.numero}"
    for f in (*VALIDAS, MONTO_NO_CUADRA, CON_RETENCION, NOTA_CREDITO, OTRA_MONEDA):
        (carpeta / f"{nombre(f)}.xml").write_bytes(xml(f))
    for f in (VALIDAS[0], VALIDAS[3], VALIDAS[8], SOLO_PDF):
        pdf(f, carpeta / f"{nombre(f)}.pdf")
    pdf(VALIDAS[5], carpeta / f"{nombre(VALIDAS[5])}.pdf", "otro")
    # Su PDF muestra un importe distinto al del XML.
    pdf(replace(VALIDAS[7], lineas=(("Tóner para impresoras", "295.00"),)), carpeta / f"{nombre(VALIDAS[7])}.pdf")
    pdf(SOLO_PDF_GENERAL, carpeta / f"{nombre(SOLO_PDF_GENERAL)}.pdf", "columnas")
    (carpeta / "copia-de-F001-0305.xml").write_bytes(xml(VALIDAS[3]) + b"\n")
    distinta = replace(VALIDAS[4], lineas=(("Alquiler de equipos de red", "330.00"),))
    (carpeta / "version-distinta-F001-0306.xml").write_bytes(xml(distinta))
    (carpeta / "danado.xml").write_bytes(xml(VALIDAS[0])[:400])
    pdf(VALIDAS[3], carpeta / "constancia-de-pago.pdf", "recibo")
    pdf(replace(SOLO_PDF, numero="E001-99"), carpeta / "diseno-desconocido.pdf", "desconocido")


if __name__ == "__main__":
    destino = Path(__file__).parent / "facturas"
    escribir(destino)
    print(f"{len(list(destino.iterdir()))} archivos en {destino}")
