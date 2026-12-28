"""Servidor local: une la base de datos, las consultas y la pantalla. Solo atiende a este equipo."""
import logging
import threading
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .adaptadores.salida.sqlite.repositorio import RepositorioSQLite
from .configuracion import Configuracion
from .aplicacion.buscar import buscar
from .dominio.busqueda import COLUMNAS, Filtros, Total
from .dominio.documento import Archivo, FacturaGuardada
from .adaptadores.salida.excel.exportador import ExportadorExcel
from .aplicacion.exportar import exportar
from .adaptadores.salida.ollama.modelo import Ollama
from .aplicacion.interpretar import Interprete
from .adaptadores.salida.carpeta import CarpetaLocal
from .adaptadores.salida.lectores.documentos import LectorLocal
from .aplicacion.procesar import procesar

registro = logging.getLogger(__name__)
WEB = Path(__file__).parent / "web"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSP = "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"

Monto = Annotated[Decimal, Field(ge=0, le=Decimal("1e12"), allow_inf_nan=False)]


class FiltrosEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    desde: date | None = None
    hasta: date | None = None
    moneda: Literal["USD", "PEN"] | None = None
    proveedor: Annotated[str, Field(pattern=r"^\d{11}$")] | None = None
    numero: Annotated[str, Field(max_length=30)] | None = None
    con_detraccion: bool | None = None
    total_minimo: Monto | None = None
    total_maximo: Monto | None = None
    texto_concepto: Annotated[str, Field(max_length=100)] | None = None
    agrupar_por_proveedor: bool = False

    def filtros(self) -> Filtros:
        return Filtros(**self.model_dump())


class Busqueda(BaseModel):
    filtros: FiltrosEntrada
    pregunta: Annotated[str, Field(max_length=500)] = ""


class Descarga(Busqueda):
    columnas: Annotated[list[Literal[*COLUMNAS]], Field(min_length=1, max_length=len(COLUMNAS))] | None = None  # None: todas

    @field_validator("columnas")
    @classmethod
    def sin_repetir(cls, columnas):
        if columnas and len(set(columnas)) < len(columnas):
            raise ValueError("Hay columnas repetidas.")
        return columnas


class Pregunta(BaseModel):
    pregunta: Annotated[str, Field(min_length=1, max_length=500)]
    anteriores: FiltrosEntrada | None = None


class NombreCorto(BaseModel):
    nombre_corto: Annotated[str, Field(max_length=80)]


@dataclass
class Proceso:
    activo: bool = False
    actual: int = 0
    cantidad: int = 0
    archivo: str = ""
    error: str | None = None
    nuevas: int = 0
    ausentes: tuple[str, ...] = ()


def _dinero(valor: Decimal) -> str:
    return str(valor.quantize(Decimal("0.01"), ROUND_HALF_UP))


def _factura(f: FacturaGuardada, pdf: str | None = None, diferencia: str | None = None) -> dict:
    return {
        "id": f.id, "numero": f.numero, "fecha": f.fecha.isoformat(), "nombre": f.nombre, "razon_legal": f.razon_legal,
        "ruc": f.ruc, "concepto": f.concepto, "moneda": f.moneda, "importe": _dinero(f.importe), "igv": _dinero(f.igv),
        "total": _dinero(f.total), "pct_detraccion": f"{(f.pct_detraccion * 100).normalize():f}",
        "detraccion": _dinero(f.detraccion), "retencion": "0.00", "neto": _dinero(f.neto),
        "origen": f.origen, "archivo": f.archivo, "pdf": pdf, "diferencia": diferencia,
        "receptor": f.receptor,
    }


def _por_revisar(a: RepositorioSQLite) -> list[Archivo]:
    """Los que no se usan y los PDF que no coinciden con su XML."""
    return [x for x in a.archivos() if x.motivo and not x.por_releer]


def _total(t: Total) -> dict:
    datos = {"moneda": t.moneda, "facturas": t.facturas, "total": _dinero(t.total), "neto": _dinero(t.neto)}
    return datos | ({"ruc": t.ruc, "nombre": t.nombre} if t.ruc else {})


def crear_app(config: Configuracion) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    proceso = Proceso()
    interprete = Interprete(Ollama(config.modelo) if config.modelo else None)
    exportador = ExportadorExcel()
    candado = threading.Lock()
    carpeta, lector = CarpetaLocal(config.carpeta_facturas), LectorLocal()
    config.carpeta_datos.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def almacen():
        a = RepositorioSQLite(config.carpeta_datos / "facturas.db")
        try:
            yield a
        finally:
            a.cerrar()

    permitidos = {f"127.0.0.1:{config.puerto}", f"localhost:{config.puerto}"}

    @app.middleware("http")
    async def proteger(request: Request, call_next):
        origen = request.headers.get("origin")
        if request.headers.get("host") not in permitidos or (origen and origen.removeprefix("http://") not in permitidos):
            return JSONResponse({"detail": "Solo se admite el acceso desde este equipo."}, 403)
        respuesta = await call_next(request)
        respuesta.headers["Content-Security-Policy"] = CSP
        respuesta.headers["X-Content-Type-Options"] = "nosniff"
        respuesta.headers["Cache-Control"] = "no-store"
        return respuesta

    @app.get("/api/estado")
    def estado() -> dict:
        avance = asdict(proceso)  # primero: si dice que terminó, lo que se lee después está completo
        existe = carpeta.existe()
        with almacen() as a:
            facturas, conocidos = a.facturas(), {x.ruta for x in a.archivos()}
            apartados, proveedores = _por_revisar(a), a.proveedores()
            ajenos = sum(x.ajeno for x in apartados)
        return {
            "demo": config.demo, "facturas": len(facturas), "revisar": len(apartados) - ajenos, "ajenos": ajenos,
            "nuevos": len(set(carpeta.archivos()) - conocidos) if existe else 0,
            "aviso": None if existe else f"No existe la carpeta {carpeta.nombre}",
            "meses": sorted({f.fecha.isoformat()[:7] for f in facturas}, reverse=True),
            "proveedores": [{"ruc": p["ruc"], "nombre": p["nombre"]} for p in proveedores],
            "proceso": avance,
        }

    def _trabajar() -> None:
        def avance(i: int, n: int, nombre: str) -> None:
            proceso.actual, proceso.cantidad, proceso.archivo = i, n, nombre

        try:
            with almacen() as a:
                resumen = procesar(carpeta, lector, a, avance)
            proceso.nuevas, proceso.ausentes = resumen.nuevas, tuple(resumen.ausentes)
        except Exception as error:
            registro.error("Fallo al procesar (%s)", type(error).__name__)
            proceso.error = f"No se pudo terminar ({type(error).__name__}). Vuelve a intentarlo."
        finally:
            proceso.activo = False

    @app.post("/api/procesar", status_code=202)
    def iniciar_proceso() -> dict:
        if not carpeta.existe():
            raise HTTPException(409, f"No existe la carpeta {carpeta.nombre}")
        with candado:
            if not proceso.activo:
                proceso.__init__(activo=True)
                threading.Thread(target=_trabajar, daemon=True).start()
        return asdict(proceso)

    @app.get("/api/revisar")
    def revisar() -> list[dict]:
        with almacen() as a:
            return [{"archivo": x.ruta, "motivo": x.motivo, "usada": x.estado == "leido", "ajeno": x.ajeno} for x in _por_revisar(a)]

    @app.post("/api/buscar")
    def buscar_facturas(b: Busqueda) -> dict:
        with almacen() as a:
            r, pdfs = buscar(a, b.filtros.filtros()), a.pdfs()
        return {
            "facturas": [_factura(f, *pdfs.get(f.id, ())) for f in r.facturas],
            "totales": [_total(t) for t in r.totales], "grupos": [_total(t) for t in r.grupos],
        }

    def enviar_pdf(relativa: str | None) -> FileResponse:
        ruta = carpeta.ubicar(relativa) if relativa else None
        if ruta is None:
            raise HTTPException(404, "No encontré ese PDF. Vuelve a procesar la carpeta.")
        return FileResponse(ruta, media_type="application/pdf", filename=Path(ruta).name, content_disposition_type="inline")

    @app.get("/api/facturas/{factura_id}/pdf")
    def ver_pdf(factura_id: int) -> FileResponse:
        with almacen() as a:
            return enviar_pdf(a.pdfs().get(factura_id, (None,))[0])

    @app.get("/api/revisar/pdf")
    def ver_pdf_apartado(archivo: str) -> FileResponse:
        with almacen() as a:  # solo se abren archivos que la aplicación ya conoce
            return enviar_pdf(next((x.ruta for x in _por_revisar(a) if x.ruta == archivo and x.tipo == "PDF"), None))

    @app.post("/api/interpretar")
    def interpretar(p: Pregunta) -> dict:
        with almacen() as a:
            proveedores, conceptos = a.proveedores(), a.conceptos()
        anteriores = p.anteriores.filtros() if p.anteriores else None
        r = interprete.interpretar(p.pregunta, date.today(), proveedores, conceptos, anteriores)
        return {"filtros": FiltrosEntrada(**asdict(r.filtros)).model_dump(mode="json"), "aviso": r.aviso, "con_ia": r.con_ia, "correcciones": r.correcciones}

    @app.post("/api/excel")
    def excel(b: Descarga) -> Response:
        ahora = datetime.now()
        with almacen() as a:
            contenido = exportar(a, exportador, b.filtros.filtros(), b.pregunta, ahora, b.columnas)
        nombre = f"facturas-{ahora:%Y-%m-%d-%H%M%S}.xlsx"
        return Response(contenido, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{nombre}"'})

    @app.put("/api/proveedores/{ruc}", status_code=204)
    def nombre_corto(ruc: str, n: NombreCorto) -> None:
        with almacen() as a:
            if not a.poner_nombre_corto(ruc, n.nombre_corto):
                raise HTTPException(404, "No existe ese proveedor.")

    @app.get("/")
    def inicio() -> FileResponse:
        return FileResponse(WEB / "index.html")

    app.mount("/web", StaticFiles(directory=WEB), name="web")
    return app
