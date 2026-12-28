# Arquitectura: Clean Architecture con puertos y adaptadores

Fecha: 2026-12-28. Estado: aprobado.

## 1. Objetivo

Separar la lógica de la aplicación de las piezas externas (SQLite, FastAPI, lxml, pdfplumber, Ollama, XlsxWriter y el disco), para poder agregar la fase 2 sin tocar lo que ya funciona y para que el orden se entienda al leer el proyecto.

**No cambia:** lo que hace la aplicación, la pantalla, la API, el esquema de la base de datos, `config.json`, los `.bat` ni el Excel.

## 2. Situación actual

Monolito modular con capas informales: 22 archivos en una carpeta. Problemas:

- Ocho módulos importan `almacen.py` (SQLite) solo por `plano()`, que quita tildes.
- `consultas.py` arma condiciones SQL.
- `procesador.py` depende directamente de SQLite, los lectores y el disco.
- Las capas no las comprueba nadie.

## 3. Estructura

```
asistente/
  dominio/
    factura.py          Factura, DocumentoInvalido, NoEsFactura, normalizar_numero
    documento.py        Archivo, FacturaGuardada, PENDIENTE
    busqueda.py         Filtros, Total, Resultado, sumas y descripción de los filtros
    validacion.py       motivo_revision, TOLERANCIA
    comparacion.py      diferencia entre un PDF y su XML
    texto.py            plano
  aplicacion/
    puertos.py          los cinco puertos
    procesar.py         caso de uso: procesar la carpeta
    buscar.py           caso de uso: buscar y totalizar
    exportar.py         caso de uso: buscar y crear el Excel
    interpretar.py      caso de uso: convertir una pregunta en filtros
    reglas.py, ortografia.py
  adaptadores/
    entrada/web/        servidor.py y estaticos/ (index.html, app.js, estilos.css)
    salida/
      sqlite/           repositorio.py, copias.py
      lectores/         documentos.py (adaptador), xml.py, pdf.py, general.py, tabla.py
      excel/            exportador.py, nombres.py
      ollama/           modelo.py, programa.py
      carpeta.py
  configuracion.py
  __main__.py, instalar.py, actualizar.py
```

`__main__.py`, `instalar.py` y `actualizar.py` conservan su lugar porque los `.bat` los llaman por ese nombre.

## 4. Regla de dependencias

| Capa | Puede importar |
|---|---|
| `dominio` | Solo `dominio` y la biblioteca estándar, sin `sqlite3`, red, procesos ni disco |
| `aplicacion` | `dominio`, `aplicacion` y la biblioteca estándar, con las mismas exclusiones |
| `adaptadores/salida` | `dominio`, `aplicacion/puertos.py` su propia carpeta y su librería. No importan otros adaptadores |
| `adaptadores/entrada` | `dominio`, `aplicacion` y FastAPI. No importan `adaptadores/salida` ni `configuracion`: reciben lo que necesitan de `__main__` |
| Arranque (`__main__`, `instalar`, `actualizar`) | Todo. `__main__` es el único que conecta la aplicación web |

`tests/test_arquitectura.py` lee los `import` de cada archivo y falla si alguno rompe la tabla.

## 5. Puertos

Se declaran con `typing.Protocol`: el adaptador los cumple por su forma, sin heredar.

| Puerto | Operaciones | Adaptador |
|---|---|---|
| `Repositorio` | `buscar(filtros)`, buscar por referencia, guardar, reemplazar y liberar facturas; archivos y su estado; proveedores; conceptos; versión del lector; `transaccion()` | `sqlite` |
| `LectorDocumentos` | `leer_xml(datos)`, `leer_pdf(datos)`, `leer_conceptos(datos)`, `version` | `lectores` |
| `ModeloIA` | `completar(instrucciones, texto, esquema)` | `ollama` |
| `Exportador` | `crear(resultado, filtros, datos de la hoja Búsqueda, columnas)` | `excel` |
| `Carpeta` | `existe()`, `archivos()`, `leer(ruta)`, `ubicar(ruta)` | `carpeta` |

- `Repositorio.buscar` recibe `Filtros`. La traducción a SQL queda dentro del adaptador.
- `leer_pdf` devuelve una `LecturaPdf`: factura exacta o general, motivo de duda, referencias y texto. El caso de uso decide qué hacer con ella; el adaptador no conoce la base.
- `Exportador` no recibe el repositorio: el caso de uso le entrega los datos ya buscados.
- `ubicar` devuelve la ruta real de un PDF y rechaza las que salen de la carpeta.
- Los errores que cruzan un puerto son propios (`DocumentoInvalido`, `SinIA`, `RespuestaInvalida`), no los de cada librería.

**No son puertos:** la fecha (se pasa como dato), el avance (es una función), la configuración, la instalación y las copias de seguridad (tareas de arranque).

## 6. Recorrido de una búsqueda

```
Navegador -> web/servidor -> interpretar (reglas; si no bastan, ModeloIA)
                          -> buscar -> Repositorio -> SQLite
```

`__main__` crea los adaptadores y se los entrega a `crear_app`. Como hoy, se abre una conexión a SQLite por petición: `crear_app` recibe una función que abre el repositorio, no una conexión compartida.

## 7. Límites

- Sin librerías de inyección de dependencias.
- Sin clases duplicadas por capa. Los modelos de Pydantic se quedan en el adaptador web, que ya los traduce.
- Se mueve y separa código; no se reescriben las reglas de lectura ni de interpretación.
- Sin módulos de compatibilidad con los nombres antiguos: se actualizan las importaciones de `tests` y `evaluacion`.

## 8. Cómo se hará

Cada paso termina con todas las pruebas pasando y su propio commit local.

1. Prueba de arquitectura y capa `dominio`.
2. Repositorio: el SQL sale de `consultas`.
3. Lectores y carpeta; el procesamiento usa los puertos.
4. Modelo de IA y exportador.
5. Web y arranque. Se activa la regla completa.

## 9. Criterios de aceptación

1. Las pruebas actuales pasan. En ellas solo cambian las importaciones y dónde se sustituyen piezas, nunca lo que comprueban.
2. La base creada por la versión anterior se abre sin cambios ni relecturas.
3. Con las facturas de ejemplo, la API y el Excel dan lo mismo antes y después.
4. La prueba de arquitectura falla al introducir a propósito una dependencia prohibida.
5. Los tres `.bat` siguen funcionando, y `actualizar.bat` pasa de la versión actual a la nueva.

## 10. Fase 2

- **Búsqueda por significado:** un puerto nuevo para los embeddings y su adaptador local.
- **OCR:** otra forma de leer dentro del adaptador de lectores.
- **Asistente con conversaciones:** un caso de uso y las operaciones para guardarlas.
