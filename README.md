# CONTROL CONCILIACIÓN PASTOR — V2.3 · TABLAS CORREGIDAS + SIGMA

Aplicación interna de AIE para conciliar un mayor contable de Banco Galicia con el resumen bancario **ya procesado en Excel** y utilizar un tercer archivo, el **Listado de clientes SIGMA**, como base maestra de identificación.

**Leyenda institucional:** Herramienta para uso interno AIE - Developers Alfonso Alderete -

## Requisitos y despliegue

- Python **3.12**.
- Streamlit **1.66.0** (versión fijada para reproducir el entorno de prueba anterior).
- Los archivos de esta carpeta deben quedar en la **raíz** del repositorio GitHub; la carpeta `assets/` debe conservarse.
- Archivo de entrada (Main file path): **`app.py`**, nunca `conciliador.py`.
- Recomendación: actualizar primero la rama **`prueba-streamlit`**, que ya ejecuta la V1, y verificar los resultados antes de actualizar `main`.
- Mantener el repositorio privado si se usa para operar datos bancarios. **Nunca** subir archivos bancarios, el listado SIGMA ni credenciales al repositorio.

### Despliegue en Streamlit Community Cloud

1. Copiar el contenido del ZIP en la raíz de `aiesanjustosf/conciliaciongalicia`, preferentemente en la rama `prueba-streamlit`.
2. Usar `app.py` como archivo principal y Python 3.12 en Advanced settings.
3. Abrir la aplicación y cargar los Excel. El archivo SIGMA es opcional solo para conservar compatibilidad con la V1; **para el cruce de identidad por CUIT hay que cargarlo o configurar la base PostgreSQL.**
4. No es necesario subir el PDF de Galicia: se usa el resumen **procesado** por la aplicación bancaria existente.

## Tres archivos de entrada

1. **Mayor contable** (XLSX): exportación de la cuenta 1110407, con Asiento, Fecha, Debe, Haber, Saldo y Cuenta Asociada. El código de `Cuenta Asociada` se recupera ahora de la cadena `000238-NOMBRE` sin perder los ceros a la izquierda.
2. **Resumen Galicia procesado** (XLSX): Fecha, Descripción, Débito, Crédito, Saldo, `Ordenante / referencia`, `CUIT / CUIL` y opcionalmente `Clasificación`.
3. **Listado de clientes SIGMA** (XLSX): exportación original que tiene un título en fila 1 y encabezados en fila 2: `Cuenta`, `Nombre`, `CUIT` y `Comercio` (las demás columnas no se requieren).

La aplicación detecta automáticamente las hojas y encabezados, valida el mes del mayor y banco y requiere que correspondan al mismo período. El listado SIGMA no depende del mes y puede renovarse cuando cambian los clientes.

## Qué hace la V2

- Valida CUIT/CUIL utilizando dígito verificador. CUIT ficticios o sin checksum válido **no** se utilizan como clave automática.
- Detecta CUIT válidos **compartidos entre varios códigos de clientes**, códigos de cuenta repetidos, CUIT faltantes y códigos del mayor que no existen en SIGMA.
- Identifica al ordenante bancario por su CUIT y al cliente del mayor por su código SIGMA; relaciona ambos **solo si apuntan a una única cuenta**.
- Conciliación automática: fecha exacta, importe exacto en centavos, mismo sentido (crédito vs. débito) y coincidencia de código de cliente resuelta por SIGMA (cuando hay padrón).
- Aun con SIGMA, nunca autoconcilia movimientos cuyo importe y fecha correspondan a varios candidatos en uno de los archivos. La V1 por nombres queda como **modo alternativo** si no hay padrón, claramente indicado.
- Si el pagador bancario es un tercero respecto del cliente del mayor, **marca la operación como candidata** para aprobación; una confirmación anterior del tercero sirve solo como sugerencia, no como validación de futuros pagos.
- Mantiene el control de saldos y el pase agrupado de comisiones, SIRCREB, IVA, percepciones, Ley 25.413, sellos e intereses, sin asignar indiscriminadamente todos los `GAST` del mayor.
- Exporta Excel con conciliados, candidatos, ambiguos, saldos, cargos, base SIGMA, problemas de CUIT y relaciones aprendidas.

## Novedades V2.1 — Visión de diferencias y validación por lote

Se mantienen los lectores, el motor contable, los controles de gastos agrupados, la identificación SIGMA y la base PostgreSQL opcional de V2.

La primera pantalla de resultados ofrece:

- **Diferencia de saldos finales** (mayor menos banco), **diferencia generada en el mes** (variación de la diferencia de saldos respecto del inicio), **diferencia del pase de gastos** cuando se configuró, y cantidad de **clientes con diferencia de importes**.
- Pestaña **Diferencias por cliente**: suma de créditos bancarios vinculados a CUIT válido y único SIGMA frente a los débitos del mayor con código SIGMA unívoco. Muestra columnas Banco, Mayor, Diferencia, cantidad de movimientos y estado. Ordena por magnitud de diferencia. Filtro solo distintos, por nombre/código y por mes o día.
- Detalle para cualquier cliente con ambas listas de movimientos y sus filas de origen, incluso si se realizaron varias transferencias a un mismo cliente.
- **Sin identificación SIGMA** separado con su total, para no adjudicar automáticamente importes a clientes desconocidos.
- Pestaña **Validación rápida**: seleccionar varias filas en una tabla y confirmarlas de una sola vez. También permite marcar todos los candidatos únicos que estén visibles tras el filtro; esto requiere confirmación expresa de que fueron revisados. No confirma por defecto, no permite pagos con dos códigos SIGMA inequívocos pero distintos ni cruces ambiguos/duplicados; estos se tratan individualmente.
- Exportación Excel agrega `Diferencias Clientes`, `Diferencias Dia` y `Sin identificar`, con trazabilidad al original.

**Cuidado contable:** el panel compara *importes agregados por cliente*. Un importe mensual igual puede ocultar movimientos distintos; y una diferencia por día puede deberse al desfase de registración. Por lo tanto `Importes iguales` no convierte los movimientos en conciliados. La conciliación 1 a 1 sigue usando sus controles anteriores. El total bancario de ingresos sin CUIT y los asientos sin código están expresamente fuera de la comparación identificada.

## Cómo conservar la base entre períodos

### Alternativa A — Sin base externa (funciona inmediatamente)

Cargar el listado SIGMA en cada nueva sesión. Las relaciones de pagadores confirmadas manualmente pueden descargarse en `Relaciones_pagadores_SIGMA.csv` desde la pestaña **Clientes SIGMA** y subirse en el campo **Relaciones de pagadores anteriores (opcional, CSV)** al siguiente mes. El archivo CSV contiene CUIT y códigos de clientes; guardarlo con acceso restringido.

**Limitación:** Streamlit Community Cloud puede reiniciar los contenedores. Los datos guardados solo en `st.session_state` no sobreviven a un cierre/reinicio de la aplicación.

### Alternativa B — Base permanente PostgreSQL (recomendada)

1. Crear una base PostgreSQL privada, por ejemplo con un proyecto Supabase y conexión PostgreSQL con SSL.
2. En Streamlit Community Cloud, abrir **App settings → Secrets** y configurar:

   ```toml
   DATABASE_URL = "postgresql://USUARIO:CLAVE@HOST:PUERTO/BASE?sslmode=require"
   ```

   **No crear ni subir un archivo `secrets.toml` con credenciales a GitHub.**
3. Reiniciar la app. Si `DATABASE_URL` está configurada, aparecerá un aviso de base permanente.
4. Cargar `Listado de clientes SIGMA.xlsx` y presionar **Guardar / actualizar base permanente SIGMA**. Esta operación sustituye el padrón de clientes anterior por la importación nueva y conserva por separado las relaciones de pagadores. Es una acción explícita, no automática.
5. A partir del siguiente período, la app podrá cargar el padrón almacenado sin volver a cargar SIGMA. También guardará explícitamente las relaciones de terceros cuando se active esa opción al confirmar una conciliación manual.

El código crea dos tablas: `aie_clientes_sigma` y `aie_relaciones_pagadores` con SQL parametrizado. La base contiene datos personales (CUIT y nombres); proteger las credenciales, restringir accesos y mantener copias de seguridad. Se debe cumplir con las políticas internas y legislación de protección de datos aplicable.

## Casos de especial cuidado

- El CUIT del banco corresponde al **ordenante**, que puede no ser el cliente al que se imputa el pago.
- Un CUIT válido que aparece en SIGMA con **dos códigos** no se asigna automáticamente a uno de ellos, ni aunque el importe coincida.
- Si la cuenta asociada del mayor no contiene código, la coincidencia queda pendiente de revisión con SIGMA cargado.
- Una confirmación manual en un período **no autoriza** a conciliar automáticamente transferencias futuras de ese pagador por ese cliente.
- Los movimientos de períodos anteriores todavía no se arrastran automáticamente en esta V2.
- No se generan ni modifican asientos contables.

## Ejecutar localmente

```bash
python -m pip install -r requirements.txt
streamlit run app.py
```

Pruebas unitarias (sin información real de clientes ni movimientos):

```bash
python -m unittest discover -s tests -v
```

## Componentes

- `app.py`: interfaz Streamlit y control manual.
- `lectores.py`: lectores de mayor y Galicia y controles de saldos.
- `clientes_sigma.py`: lector y validación del padrón, enriquecimiento por identidad, y recuperación de relaciones CSV.
- `conciliador.py`: reglas de conciliación, candidatos y pase de gastos (sin cambios).
- `diferencias.py`: agregaciones monetarias por cliente y fecha para el tablero, sin alterar el motor.
- `persistencia.py`: PostgreSQL **opcional**; sin conexión la app funciona en modo temporal.
- `reportes.py`: exportación Excel.
- `tests/`: pruebas reproducibles.
- `assets/`: logo/favicons AIE.

**Importante:** comparar el resultado de esta V2 con las conciliaciones manuales del mismo período antes de utilizarla como control contable definitivo.

## Ajuste V2.3: compatibilidad de visualización de tablas

- Se evita el error `ValueError` de Streamlit/PyArrow al mostrar asientos o descripciones del mayor donde Excel mezcla números y texto.
- `presentacion.py` prepara copias de las tablas únicamente para pantalla; **no altera montos, conciliación, saldos ni Excel exportado**.
- La grilla de validación rápida también se normaliza para evitar el mismo inconveniente.

## Versión 2.5 – Asientos CCPC / CHESS con cliente en la observación

Cuando un asiento del mayor está registrado como `CCPC / asiento chess` y no tiene
`Cuenta Asociada`, la app analiza `Observacion`, por ejemplo `transf pietrani 19-10`.

- Busca apellidos **exactos y únicos** dentro del padrón SIGMA y los atribuye al
  cliente para el tablero de **diferencias agregadas por cliente**. Conserva la
  referencia de la fila original y muestra que el vínculo surgió de la observación.
- Si aparece un apellido con **un posible error de escritura**, propone el cliente
  pero no lo incorpora al total hasta que el operador lo confirme. Puede confirmar
  varios asientos de una vez desde el apartado **Identificación de clientes por SIGMA**.
- Si hay más de una cuenta SIGMA para el mismo apellido, no asigna ninguna.
- Si el asiento ya trae un código en `Cuenta Asociada`, ese código prevalece:
  una observación no puede sobrescribirlo.
- Los asientos reconocidos por observación nunca quedan **conciliados 1:1**
  automáticamente solo por ese nombre. Deben mantenerse los controles de importe,
  fecha, contraparte y duplicados; los asientos globales se comparan por total.
- El Excel de resultados agrega la hoja **Asientos Observacion**, donde se puede
  auditar el origen de las asociaciones y las sugerencias pendientes.

**Ejemplo real del SIGMA suministrado:** `PIETRANI PABLO DARIO` corresponde al
código `000252`. `transf pietrani` produce una asociación exacta y orientativa;
`transf pietroni` queda como sugerencia por parecido para revisión.

La V2.5 conserva la estética AIE y el resto de la conciliación de la V2.4. No
cambia los importes de los archivos ni registra asientos en el sistema contable.

## Versión 2.6 – Visualización de tablas sin errores Arrow

La V2.5 podía fallar con `ValueError` / PyArrow al presentar el detalle de asientos CHESS reconocidos por `Observacion`, aun después de intentar convertir las columnas de tipo `object`.

- `presentacion.py` ahora prepara una vista normal (que preserva columnas numéricas y fechas), **más una vista alternativa enteramente textual** y compatible con PyArrow, con importes en formato argentino.
- `ver_tabla()` prueba la vista normal; si Streamlit rechaza algún campo, vuelve a mostrar los mismos registros con tipos uniformes. Como último recurso presenta una tabla HTML sin utilizar Arrow (hasta 400 filas en esa vista, con acceso al Excel completo).
- La grilla de validación por lote usa también tipos seguros para el editor. Si la grilla fallara, habilita un selector alternativo para continuar.
- La normalización es exclusivamente para pantalla: **no se alteran los DataFrames de conciliación, el motor, los saldos ni los cálculos que alimentan el Excel exportado**.
- Se incorporaron pruebas de regresión con asientos mixtos, textos, fechas, nulos y filas identificadas por observación.

### Instalación

Reemplazar los archivos de la V2.5 en GitHub (rama que tiene el despliegue de Streamlit funcionando), incluido `presentacion.py` y `app.py`. La aplicación principal sigue siendo `app.py` con Python 3.12. No cargar el padrón SIGMA ni los resúmenes bancarios al repositorio público.
