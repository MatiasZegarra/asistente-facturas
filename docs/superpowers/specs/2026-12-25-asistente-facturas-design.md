# Asistente local de facturas: diseño de la fase 1

Fecha: 2026-12-25. Estado: aprobado.

> Desde el 2026-12-28 el código se ordena según `2026-12-28-arquitectura-design.md`. Los nombres de módulos de este documento son los de la fase 1.

## 1. Objetivo

Buscar facturas electrónicas de SUNAT escribiendo con palabras propias y descargar el resultado en un Excel con el formato que ya se usa. Los datos nunca salen de la laptop Windows donde están las facturas.

**Incluye:** leer XML y PDF de una carpeta, buscar, ver el detalle de una factura y exportar a Excel.

**No incluye:** vencimientos y pagos parciales, importar las facturas del Excel actual, varios usuarios, OCR y búsqueda por significado (fase 2).

## 2. Decisiones tomadas

| Tema | Decisión |
|---|---|
| Privacidad | 100 % local; internet solo para instalar y actualizar |
| Facturas consultables | Solo las de la carpeta |
| Fuente de los datos | XML; PDF como respaldo |
| Montos y filtros | Código y SQLite, nunca la IA |
| Pantalla | Secciones en la barra lateral (opción A de `docs/maquetas/barra-lateral.html`, 2026-12-27), con resumen de 7 columnas |
| Excel | Formato completo de 16 columnas; las dos últimas son estatus y fecha de pago (desde el 2026-12-28). Opcional: solo las columnas de la pantalla |
| Detracción | Con decimales, en la moneda de la factura |
| Desarrollo | Mac con facturas ficticias; uso real en Windows |
| Código | Repositorio privado; público como portafolio después de revisarlo |

## 3. Arquitectura

```
Carpeta (XML + PDF) -> Lectores -> Validación -> SQLite -> Consultas -> Pantalla
                                       |                      ^    \--> Excel
                                 Para revisar                 |
                                            Pregunta -> Intérprete (IA local)
```

| Componente | Responsabilidad | Depende de |
|---|---|---|
| Lector XML | Convertir una factura UBL 2.1 en datos | lxml |
| Lector PDF | Lo mismo para cada diseño conocido | pdfplumber |
| Validación | Comprobar montos, detectar duplicados y separar lo dudoso | Nada externo |
| Almacén | Guardar y recuperar facturas | SQLite |
| Intérprete | Convertir la pregunta en filtros | Ollama |
| Consultas | Aplicar filtros y calcular totales por moneda | Almacén |
| Exportador | Crear el Excel | XlsxWriter (guarda el resultado de las fórmulas) |
| Servidor y pantalla | Unir todo en el navegador | FastAPI, HTML, CSS y JavaScript |

Se usa Python 3.13 con versiones fijas de las librerías.

## 4. Origen de cada columna

La ruta indicada es la del XML UBL. "Comprobado" significa que coincidió con la factura de muestra y su fila del Excel.

| # | Columna | Origen | Comprobado |
|---|---|---|---|
| 1 | Nro. de factura | `Invoice/ID` | Sí |
| 2 | Fecha de emisión | `IssueDate` | Sí |
| 3 | Razón social | Nombre corto según el RUC; si no hay, nombre legal del XML | Sí |
| 4 | RUC | RUC del emisor (`AccountingSupplierParty`) | Sí |
| 5 | Concepto | Descripciones de todas las líneas, unidas | Sí |
| 6 | Moneda | `DocumentCurrencyCode`: USD es Dólares, PEN es Soles | Sí |
| 7 | Importe | `LegalMonetaryTotal/LineExtensionAmount` | Sí |
| 8 | IGV | `TaxTotal/TaxAmount` | Sí |
| 9 | Importe total | Fórmula: importe + IGV | Sí |
| 10 | Detracción (12%) | Fórmula: importe total × porcentaje del XML; 0 si no indica detracción | Sí |
| 11 | Retención | 0; si un XML la indica, la factura va a revisión hasta definir la regla | Siempre 0 o vacía en el Excel |
| 12 | Monto neto | Fórmula: total − detracción − retención | Sí |
| 13 | Comentarios | Encabezado con celdas vacías | No aplica |
| 14 | Emitida a | Nombre legal del receptor (`AccountingCustomerParty`); en PDF, junto a "Señores" o "Cliente" | No |
| 15-16 | Estatus, fecha de pago | Lo que la persona marca en la pantalla (desde el 2026-12-28): `CANCELADO`, que significa pagada, y su fecha. Se guardan por RUC y número en la tabla `pagos`, así que no se pierden al volver a leer la factura | No aplica |

El monto de detracción del XML viene en soles aunque la factura sea en dólares. Por eso se usa el porcentaje y no ese monto.

## 5. Procesar la carpeta

1. Se calcula una huella del contenido de cada archivo y se omiten los ya leídos.
2. Se leen primero los XML. Cada PDF se une a su factura por RUC del emisor y número.
3. Se valida y se guarda. Un archivo que falla no detiene a los demás.

| Situación | Resultado |
|---|---|
| Factura repetida con los mismos datos | Se guarda una vez |
| Misma factura con datos distintos | Para revisar; se conserva la primera |
| XML y PDF distintos | Vale el XML y se marca la diferencia |
| Importe + IGV no da el total del XML (diferencia mayor a 0.02) | Para revisar |
| PDF sin XML y con diseño conocido | Se usa, indicando que el origen es el PDF |
| PDF sin XML y con diseño desconocido, o dañado | Para revisar |
| Nota de crédito o débito, o moneda distinta de USD y PEN | Para revisar, "tipo no admitido" |
| Archivo borrado de la carpeta | La factura se conserva y se avisa |

Lo que está en "para revisar" no aparece en los resultados ni en los totales. La pantalla siempre muestra cuántos documentos hay en ese estado.

## 6. Datos guardados

- **proveedores:** RUC, razón social legal, nombre corto.
- **facturas:** RUC, número, fecha, moneda, importe, IGV, total, porcentaje de detracción, origen. Única por RUC + número.
- **lineas:** factura, orden, descripción.
- **archivos:** ruta, huella, tipo, estado, motivo, factura asociada.

Los montos se guardan como decimales exactos, no como coma flotante. Los nombres cortos se cargan una vez desde el Excel actual, en la laptop Windows; cuando un RUC tiene varios, se elige uno. Se pueden cambiar en el detalle de la factura.

## 7. Buscar

El modelo recibe la pregunta, la fecha de hoy y la lista de proveedores, y devuelve solo estos filtros en JSON:

`desde`, `hasta`, `moneda`, `proveedor`, `numero`, `con_detraccion`, `total_minimo`, `total_maximo`, `texto_concepto`, `agrupar_por_proveedor`, `no_admitida`.

- El código valida la respuesta y arma la consulta con parámetros. **La IA no escribe SQL ni ve montos.**
- La pantalla muestra lo que entendió, y se puede corregir con menús sin volver a usar la IA.
- Las preguntas de seguimiento ("solo en dólares") parten de los filtros anteriores.
- Los totales van siempre separados por moneda.
- Los menús y "Total por proveedor" no usan IA.
- Si la IA no responde, o su respuesta no es válida, se avisa y se ofrecen los menús.
- Si se pregunta por pagos pendientes, se explica que esa información no está en la aplicación.

El modelo tendrá entre 3 y 4 mil millones de parámetros. Se elegirá midiendo dos o tres en la laptop Windows (i7-1165G7, 16 GB de RAM, sin tarjeta gráfica dedicada).

## 8. Pantalla

La referencia es la opción A de `docs/maquetas/barra-lateral.html`. La barra lateral tiene tres secciones con su cantidad y el botón para procesar la carpeta:

- **Facturas:** buscador arriba, menús, una sola tabla y panel de detalle con el cálculo del monto neto. Cada búsqueda reemplaza a la anterior y puede partir de ella. La tabla muestra número, fecha, razón social, emitida a, concepto, total y neto; las columnas se pueden cambiar.
- **Marcar varias:** cada fila tiene una casilla, y la del encabezado selecciona todo el resultado. Se guardan todas o ninguna, no se tocan las ya canceladas y se puede deshacer. La maqueta es `docs/maquetas/seleccion.html`.
- **Por revisar:** facturas que no se pudieron usar y PDF que no coinciden con su XML, con su motivo.
- **No son facturas:** notas de crédito, recibos y otros documentos. No requieren ninguna acción.

No hay historial: las búsquedas no son conversaciones.

## 9. Excel

- **Hoja "Facturas":** el formato completo, o solo las columnas elegidas en pantalla. Total, detracción y monto neto llevan fórmula si están las columnas de las que dependen. Si hay dos monedas y algún monto, siempre se incluye la moneda.
- **Hoja "Búsqueda":** pregunta, filtros, fecha y número de documentos sin revisar.
- **Hoja "Totales":** solo si se pidió agrupar por proveedor.
- Cada descarga crea un archivo nuevo. El Excel original no se modifica.
- Los textos de las facturas se escriben como texto, nunca como fórmula.

## 10. Privacidad y seguridad

- El servidor y Ollama solo aceptan conexiones de la propia laptop. Se usan modelos descargados, no los que Ollama ofrece en la nube.
- La pantalla no carga nada de internet.
- El lector XML no resuelve entidades externas.
- Las facturas, la base de datos y la configuración viven fuera del repositorio, por ejemplo en `C:\FacturasDatos`.
- Los registros de errores guardan el nombre del archivo y el motivo, no su contenido.
- Se recomienda activar el cifrado de disco de Windows.
- Claude no lee documentos reales: el desarrollo usa facturas ficticias.

## 11. Instalación en Windows

El código llega por Git desde un repositorio privado. `instalar.bat` prepara Python, las librerías, Ollama y el modelo; `iniciar.bat` abre la aplicación; `actualizar.bat` descarga la última versión. Desde Windows no se sube nada.

La base se puede reconstruir procesando la carpeta. Los nombres cortos no, así que se hace una copia de seguridad diaria.

## 12. Pruebas y criterios de aceptación

1. Con las facturas ficticias, las 12 columnas con datos coinciden exactamente con lo esperado.
2. Procesar dos veces la misma carpeta no cambia el resultado.
3. Cada situación de la sección 5 tiene una prueba.
4. El intérprete acierta al menos 27 de 30 preguntas de prueba en la laptop Windows.
5. Una búsqueda sin IA responde en menos de 1 segundo con 1,000 facturas.
6. La aplicación busca y exporta sin conexión a internet.
7. En Windows, 10 facturas reales comparadas a mano coinciden con el Excel actual.

## 13. Portafolio

El repositorio incluye solo facturas ficticias y un diseño de PDF de ejemplo. Los lectores que imiten el PDF de un proveedor real se guardan fuera. Antes de publicarlo se revisa también el historial y se confirma que haya permiso para mostrar el código.

## 14. Por comprobar durante el desarrollo

- Solo se ha visto un XML y un diseño de PDF. Otros emisores pueden incluir descuentos, cargos u operaciones sin IGV.
- Retención: ningún caso visto.
- Detracción con un porcentaje distinto de 12 %: se usaría el del XML, aunque el encabezado diga 12 %.

## 15. Fase 2

Búsqueda por significado en los conceptos, con embeddings locales. Encontraría las facturas candidatas; los montos seguirían saliendo de SQLite. Los resultados parecidos irían en el buscador de Facturas, separados de los exactos.

Si se añaden conversaciones guardadas, tendrían su propia sección, "Asistente", en la barra lateral.
