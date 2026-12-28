"""Lee una factura electrónica de SUNAT (UBL 2.1)."""
from datetime import date
from decimal import Decimal, InvalidOperation

from lxml import etree

from ....dominio.factura import DocumentoInvalido, Factura, NoEsFactura

NS = {
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}
OTROS = {"CreditNote": "nota de crédito", "DebitNote": "nota de débito", "ApplicationResponse": "constancia de recepción de SUNAT"}
CODIGO_RETENCION = "62"


def _texto(nodo, ruta: str) -> str:
    hallado = nodo.find(ruta, NS)
    return " ".join((hallado.text or "").split()) if hallado is not None else ""


def _obligatorio(nodo, ruta: str, nombre: str) -> str:
    valor = _texto(nodo, ruta)
    if not valor:
        raise DocumentoInvalido(f"Falta {nombre}.")
    return valor


def _decimal(texto: str, nombre: str) -> Decimal:
    try:
        valor = Decimal(texto)
    except InvalidOperation:
        valor = Decimal("NaN")
    if not valor.is_finite():
        raise DocumentoInvalido(f"No se entiende {nombre}.")
    return valor


def _porcentaje_detraccion(raiz) -> Decimal:
    declarada = any(_texto(p, "cbc:ID").lower() == "detraccion" for p in raiz.findall("cac:PaymentMeans", NS))
    for termino in raiz.findall("cac:PaymentTerms", NS):
        if _texto(termino, "cbc:ID").lower() != "detraccion":
            continue
        texto = _texto(termino, "cbc:PaymentPercent")
        if texto:
            valor = _decimal(texto, "el porcentaje de detracción")
            # Unos emisores escriben 12.00 y otros 0.12.
            return valor / 100 if valor >= 1 else valor
        declarada = True
    if declarada:
        raise DocumentoInvalido("Indica detracción, pero falta su porcentaje.")
    return Decimal(0)


def leer_xml(contenido: bytes) -> Factura:
    lector = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    try:
        raiz = etree.fromstring(contenido, lector)
    except (etree.XMLSyntaxError, ValueError):
        raise DocumentoInvalido("El XML está dañado o incompleto.") from None
    if raiz.getroottree().docinfo.internalDTD is not None:
        raise DocumentoInvalido("El XML contiene una DTD, que no se admite por seguridad.")

    tipo = etree.QName(raiz).localname
    if tipo != "Invoice":
        raise NoEsFactura(OTROS[tipo]) if tipo in OTROS else DocumentoInvalido(f"Tipo no admitido: {tipo}.")
    codigo = _texto(raiz, "cbc:InvoiceTypeCode")
    if codigo == "03":
        raise NoEsFactura("boleta de venta")
    if codigo != "01":
        raise DocumentoInvalido(f"Tipo no admitido: comprobante {codigo or 'sin código'}.")

    emisor = "cac:AccountingSupplierParty/cac:Party/"
    fecha = _obligatorio(raiz, "cbc:IssueDate", "la fecha de emisión")
    try:
        dia = date.fromisoformat(fecha)
    except ValueError:
        raise DocumentoInvalido("No se entiende la fecha de emisión.") from None

    monto = lambda ruta, nombre: _decimal(_obligatorio(raiz, ruta, nombre), nombre)
    conceptos = (_texto(n, "cac:Item/cbc:Description") for n in raiz.findall("cac:InvoiceLine", NS))
    return Factura(
        ruc=_obligatorio(raiz, emisor + "cac:PartyIdentification/cbc:ID", "el RUC del emisor"),
        razon_legal=_obligatorio(raiz, emisor + "cac:PartyLegalEntity/cbc:RegistrationName", "la razón social"),
        numero=_obligatorio(raiz, "cbc:ID", "el número de factura"),
        fecha=dia,
        moneda=_obligatorio(raiz, "cbc:DocumentCurrencyCode", "la moneda"),
        importe=monto("cac:LegalMonetaryTotal/cbc:LineExtensionAmount", "el importe"),
        igv=monto("cac:TaxTotal/cbc:TaxAmount", "el IGV"),
        total=monto("cac:LegalMonetaryTotal/cbc:PayableAmount", "el importe total"),
        pct_detraccion=_porcentaje_detraccion(raiz),
        conceptos=tuple(c for c in conceptos if c),
        retencion=any(
            _texto(c, "cbc:AllowanceChargeReasonCode") == CODIGO_RETENCION for c in raiz.findall("cac:AllowanceCharge", NS)
        ),
        origen="XML",
        receptor=_texto(raiz, "cac:AccountingCustomerParty/cac:Party/cac:PartyLegalEntity/cbc:RegistrationName"),
    )
