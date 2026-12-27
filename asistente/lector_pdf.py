"""Lee facturas en PDF digital. El XML es la fuente principal: el PDF lo acompaña o, si falta, lo reemplaza."""
import io
import logging
import re
from datetime import date
from decimal import Decimal, InvalidOperation

import pdfplumber

from .almacen import plano
from .lector_general import leer_receptor
from .modelo import DocumentoInvalido, Factura, NoEsFactura, normalizar_numero

# Sus avisos podrían incluir texto de la factura.
logging.getLogger("pdfminer").setLevel(logging.CRITICAL)
PAGINAS = 20
MONTO = r"(?:US\$|S/)\s*([\d,]+\.\d{2})"
NOTA = re.compile(r"^\W*nota de (?:credito|debito)", re.MULTILINE)
# Títulos de otros documentos, en sus primeros renglones. «Recibo: 123» es un dato, no un título.
RECIBO = re.compile(
    r"^\W*(recibo|constancia de (?:pago|transferencia|deposito|operacion)|comprobante de (?:pago(?! electronic)|transferencia|deposito|operacion|retencion|percepcion)"
    r"|voucher|boleta de venta)\b(?!\s*:)"
)
TITULO_FACTURA = re.compile(r"\bfactura\b.{0,12}\belectronica\b|^\W*factura\W*$|^\W*factura\W+(?:n\w{0,2}\W+)?[fe][a-z0-9]{3}\s*-")
CITA = re.compile(r"modifica|referencia|relacionad|\b(?:pago|cancelacion|abono) (?:de|a)\b")  # nombra una factura, no es su título
RENGLONES_TITULO = 10


def tipo_ajeno(texto: str) -> str | None:
    """Qué otro documento es. None si es una factura o si hay dudas: así no se esconde una factura."""
    lineas = [l for l in plano(texto).splitlines() if l.strip()]
    factura = next((i for i, l in enumerate(lineas) if TITULO_FACTURA.search(l) and not CITA.search(l)), None)
    nota = next((i for i, l in enumerate(lineas) if NOTA.search(l)), None)
    if nota is not None and (factura is None or nota < factura):
        return "nota de crédito o débito"
    if factura is not None:
        return None
    titulo = next((m[1] for l in lineas[:RENGLONES_TITULO] if (m := RECIBO.match(l))), None)
    return titulo and re.sub(r"(deposi|operaci|retenci|percepci)(to|on)", lambda m: m[1].replace("posi", "pósi") + m[2].replace("on", "ón"), titulo)


def leer_texto(datos: bytes) -> str:
    try:
        with pdfplumber.open(io.BytesIO(datos)) as documento:
            texto = "\n".join(p.extract_text() or "" for p in documento.pages[:PAGINAS])
    except Exception:  # la librería lanza errores muy variados según el daño
        raise DocumentoInvalido("El PDF está dañado o protegido con contraseña.") from None
    if not texto.strip():
        raise DocumentoInvalido("El PDF no tiene texto: parece escaneado.")
    if tipo := tipo_ajeno(texto):
        raise NoEsFactura(tipo)
    if NOTA.search(plano(texto)):  # también tiene título de factura
        raise DocumentoInvalido("Parece una nota de crédito o débito, pero también menciona una factura electrónica.")
    return texto


def referencias(texto: str) -> list[tuple[str, str]]:
    """Combinaciones de RUC y número de factura que aparecen, en orden. Sirven para buscar su XML."""
    rucs = dict.fromkeys(re.findall(r"(?<!\d)\d{11}(?!\d)", texto))
    numeros = re.findall(r"\b([A-Z][A-Z0-9]{3})\s*[-–]\s*(\d{1,8})\b", texto.upper())
    claves = dict.fromkeys(normalizar_numero(f"{serie}-{correlativo}") for serie, correlativo in numeros)
    return [(ruc, clave) for clave in claves for ruc in rucs]


def _diseno_ejemplo(texto: str) -> Factura | None:
    def dato(patron: str) -> str | None:
        m = re.search(patron, texto, re.MULTILINE)
        return m[1].strip() if m else None

    ruc, numero = dato(r"^RUC: (\d{11})$"), dato(r"^Nro\. ([A-Z0-9]{4}-\d{1,8})$")
    fecha, moneda = dato(r"^F\. EMISIÓN: (\d{2}-\d{2}-\d{4})$"), dato(r"^MONEDA: (.+)$")
    importe, igv, total = (dato(rf"^{t} {MONTO}$") for t in ("Total Gravado", r"Total IGV \d+%", "Importe Total"))
    conceptos = tuple(m[0].strip() for m in re.findall(rf"^(.+) \| {MONTO}$", texto, re.MULTILINE))
    if not all((ruc, numero, fecha, moneda, importe, igv, total, conceptos)):
        return None
    dinero = lambda v: Decimal(v.replace(",", ""))
    try:
        return Factura(
            ruc=ruc, razon_legal=texto.strip().splitlines()[0].strip(), numero=numero,
            fecha=date(*map(int, reversed(fecha.split("-")))),
            moneda={"DÓLARES AMERICANOS": "USD", "SOLES": "PEN"}.get(moneda, moneda),
            importe=dinero(importe), igv=dinero(igv), total=dinero(total),
            pct_detraccion=Decimal(dato(r"^OPERACIÓN SUJETA A DETRACCIÓN: ([\d.]+)%$") or 0) / 100,
            conceptos=conceptos, origen="PDF", retencion="retencion" in plano(texto), receptor=leer_receptor(texto),
        )
    except (ValueError, InvalidOperation):
        return None


# Diseños que se leen con exactitud. Para los demás está el lector general.
DISENOS = (_diseno_ejemplo,)


def leer_conocido(texto: str) -> Factura | None:
    """La factura, o None si ningún diseño conocido coincide."""
    return next((f for diseno in DISENOS if (f := diseno(texto))), None)


def diferencia(xml: Factura, pdf: Factura | None, texto: str) -> str | None:
    """En qué no coincide el PDF con el XML. Con un diseño desconocido solo se puede comprobar el total."""
    if pdf is None:
        con_comas = f"{xml.total:,.2f}"
        formas = {con_comas, con_comas.translate(str.maketrans(",.", ".,")), f"{xml.total:.2f}", f"{xml.total:.2f}".replace(".", ",")}
        if any(re.search(rf"(?<![\d.,]){re.escape(f)}(?!\d)", texto) for f in formas):
            return None
        return f"No encontré en el PDF el total que indica el XML ({con_comas})."
    monto = lambda v: f"{v:,.2f}"
    campos = {
        "fecha": ("fecha", lambda v: v.strftime("%d/%m/%Y")), "moneda": ("moneda", str), "importe": ("importe", monto),
        "igv": ("IGV", monto), "total": ("total", monto), "pct_detraccion": ("detracción", lambda v: f"{(v * 100).normalize():f}%"),
    }
    partes = [
        f"{nombre} {ver(getattr(pdf, c))} en el PDF y {ver(getattr(xml, c))} en el XML"
        for c, (nombre, ver) in campos.items() if getattr(pdf, c) != getattr(xml, c)
    ]
    return f"El PDF no coincide con el XML: {'; '.join(partes)}. Se usa el XML." if partes else None
