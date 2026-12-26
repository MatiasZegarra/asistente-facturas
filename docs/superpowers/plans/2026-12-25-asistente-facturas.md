# Plan de trabajo: Asistente local de facturas (fase 1)

**Objetivo:** buscar facturas de SUNAT con palabras propias y descargar un Excel de 15 columnas, sin que los datos salgan de la laptop Windows.

**Diseño:** `docs/superpowers/specs/2026-12-25-asistente-facturas-design.md`

**Con qué:** Python 3.13, lxml, pdfplumber, SQLite, FastAPI, Ollama, openpyxl y pytest.

**Reglas para todos los pasos**
- Solo facturas ficticias en la Mac y en el repositorio; Claude no abre documentos reales.
- Primero la prueba, después el código. Cada paso termina con sus pruebas en verde y un commit local.
- Montos en decimales exactos. La IA solo elige filtros: no calcula ni escribe SQL.

## Pasos

1. **Preparar el proyecto.** Renombrar la carpeta a `asistente-facturas`, crear su propio repositorio Git, excluir datos reales y fijar versiones. Listo cuando `pytest` corre en la Mac.
2. **Crear facturas ficticias.** Generador de XML y PDF: dólares, soles, con y sin detracción, varias líneas, repetidas, dañadas y notas de crédito.
3. **Leer XML** (`lector_xml.py`). Listo cuando los datos de cada factura ficticia salen exactos y las entidades externas quedan bloqueadas.
4. **Validar y guardar** (`validacion.py`, `almacen.py`). Duplicados, montos que no cuadran y "para revisar". Listo cuando cada caso de la sección 5 del diseño tiene su prueba, salvo los de PDF.
5. **Procesar la carpeta** (`procesador.py`). Leer solo lo nuevo y seguir si un archivo falla. Listo cuando procesar dos veces da el mismo resultado.
6. **Consultar** (`consultas.py`). Filtros combinados, totales por moneda y por proveedor. Listo cuando responde en menos de 1 segundo con 1,000 facturas.
7. **Exportar a Excel** (`exportador.py`). Las 15 columnas con fórmulas, más las hojas "Búsqueda" y "Totales". Listo cuando los valores calculados coinciden con lo esperado.
8. **Construir la pantalla** (`servidor.py`, `web/`). Convertir la maqueta aprobada en la aplicación real, con menús y búsquedas sugeridas. **Primera revisión tuya: ya se usa completa, aún sin IA.**
9. **Leer PDF** (`lector_pdf.py`). Unir cada PDF con su XML y leer un diseño de ejemplo. Lo desconocido va a revisión.
10. **Agregar la IA local** (`interprete.py`). Preguntas libres y de seguimiento; si falla, quedan los menús. Listo con al menos 27 de 30 preguntas correctas en la Mac.
11. **Preparar Windows.** `instalar.bat`, `iniciar.bat`, `actualizar.bat`, nombres cortos desde tu Excel y copia de seguridad diaria.
12. **Probar en la laptop Windows.** Facturas ficticias, elección del modelo midiendo allí (27 de 30), uso sin internet y 10 facturas reales que tú comparas con tu Excel. **Segunda revisión tuya.**
13. **Preparar el portafolio.** README con diagrama, capturas y resultados medidos; revisión del historial antes de hacerlo público.

## Lo que necesito de ti
- **Antes del paso 1:** tu visto bueno a este plan, que incluye el cambio de nombre y los commits locales.
- **Antes del paso 11:** una cuenta de GitHub. Te pediré confirmación antes de subir algo.
- **En el paso 12:** ejecutar tú la prueba con facturas reales y contarme los errores sin datos de proveedores.

## Riesgos
- Solo conocemos la estructura de un XML y un PDF. Otros emisores pueden exigir ajustes en los pasos 3 y 9.
- La IA puede ir lenta en Windows sin tarjeta gráfica. Los menús y las búsquedas sugeridas no dependen de ella.
- El diseño del PDF real de tu proveedor queda fuera del repositorio, así que su lector se ajusta en la laptop Windows.
