"""CONTROL CONCILIACIÓN PASTOR · Herramienta interna AIE."""
from __future__ import annotations

import base64
import hashlib
from pathlib import Path

import pandas as pd
import streamlit as st
from PIL import Image

from conciliador import CATEGORIAS_GASTOS, analizar_gastos, conciliar, sugerido_como_pase
from clientes_sigma import leer_sigma, enriquecer_movimientos, resumen_sigma, cuit_valido, codigo_cliente, leer_relaciones_csv
import persistencia
from lectores import ArchivoInvalido, leer_banco, leer_mayor, validar_periodo
from reportes import generar_excel
from diferencias import analizar_diferencias_clientes, conflicto_identidad_en_lote
from presentacion import preparar_tabla_visual, preparar_tabla_texto_seguro

BASE = Path(__file__).resolve().parent
LOGO = BASE / "assets" / "logo_aie.png"
FAVICON = BASE / "assets" / "favicon.ico"

st.set_page_config(
    page_title="CONTROL CONCILIACIÓN PASTOR",
    page_icon=Image.open(FAVICON),
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown("""
<style>
  .block-container {max-width: 1180px; padding-top: 1.25rem; padding-bottom: 3rem;}
  h1, h2, h3 {color: #111827;}
  [data-testid="stSidebar"] {display: none;}
  .aie-header {text-align: center; margin: .2rem auto 2rem;}
  .aie-header img {display: block; max-width: 165px; height: auto; margin: auto auto .85rem;}
  .aie-title {margin: 0; font-size: clamp(1.85rem, 3vw, 2.65rem); font-weight: 800;
      letter-spacing: -.045em; line-height: 1.15; color: #111827;}
  .aie-subtitle {margin: .65rem 0 0; color: #566477; font-size: .98rem;}
  .aie-step {margin: .6rem 0 .55rem; color: #475569; font-size: .82rem;
      font-weight: 700; letter-spacing: .06em; text-transform: uppercase;}
  div[data-testid="stMetric"] {border: 1px solid #E2E8F0; padding: 13px 15px;
      background: #F8FAFC; border-radius: 12px; min-height: 108px;}
  div[data-testid="stMetricLabel"] {font-weight: 600;}
  div[data-testid="stMetricValue"] {font-size: 1.48rem;}
  [data-testid="stFileUploader"] section {background-color: #F8FAFC;
      border-color: #CFDAE8; border-radius: 10px;}
  .aie-footer {border-top: 1px solid #E2E8F0; margin-top: 3rem;
      padding-top: 1.2rem; text-align: center; color: #64748B; font-size: .87rem;}
  @media (max-width: 650px) {
    .block-container {padding-top: .7rem;}
    .aie-header img {max-width: 125px;}
    .aie-title {font-size: 1.85rem;}
  }
</style>
""", unsafe_allow_html=True)


def moneda(cent: int | float) -> str:
    neg = cent < 0
    n = abs(int(cent)) / 100
    entero, dec = f"{n:,.2f}".split(".")
    s = entero.replace(",", ".") + "," + dec
    return f"{'−' if neg else ''}$ {s}"


def ver_tabla(df: pd.DataFrame, mensaje: str) -> None:
    """Nunca interrumpe la app por incompatibilidades de visualización Arrow.

    La conversión afecta exclusivamente a la copia de pantalla, no a los
    cálculos, relaciones SIGMA ni al Excel que se exporta.
    """
    if df is None or df.empty:
        st.info(mensaje)
        return
    altura = min(490, max(160, 42 * (len(df) + 1)))
    try:
        st.dataframe(preparar_tabla_visual(df), use_container_width=True,
                     hide_index=True, height=altura)
    except Exception:
        # Algunos datos Excel provocan ValueError/ArrowInvalid incluso cuando
        # la columna tiene dtype object/string. Reintento solo con Unicode.
        try:
            st.dataframe(preparar_tabla_texto_seguro(df), use_container_width=True,
                         hide_index=True, height=altura)
        except Exception:
            # Contingencia independiente de Arrow, para no ocultar la tabla.
            st.caption("Vista alternativa de la tabla (modo de compatibilidad).")
            st.markdown(preparar_tabla_texto_seguro(df.head(400)).to_html(
                index=False, escape=True, border=0, classes="aie-fallback-table"
            ), unsafe_allow_html=True)
            if len(df) > 400:
                st.caption("Mostrando las primeras 400 filas; el Excel exportado conserva todas.")


logo_b64 = base64.b64encode(LOGO.read_bytes()).decode("ascii")
st.markdown(
    '<div class="aie-header">'
    f'<img src="data:image/png;base64,{logo_b64}" alt="Logo AIE"/>'
    '<h1 class="aie-title">CONTROL CONCILIACIÓN PASTOR</h1>'
    '<p class="aie-subtitle">Banco Galicia · Comparación del mayor contable con el resumen procesado</p>'
    '</div>', unsafe_allow_html=True,
)

st.markdown('<div class="aie-step">01 / Cargar archivos de trabajo</div>', unsafe_allow_html=True)
with st.container(border=True):
    c_mayor, c_banco, c_sigma = st.columns(3, gap="medium")
    with c_mayor:
        archivo_mayor = st.file_uploader(
            "1. Mayor contable", type=["xlsx"], key="mayor_uploader",
            help="Excel del mayor de Banco Galicia correspondiente al mes a conciliar.",
        )
        st.caption("Excel del mayor del período.")
    with c_banco:
        archivo_banco = st.file_uploader(
            "2. Resumen Galicia procesado", type=["xlsx"], key="banco_uploader",
            help="Excel generado por el procesador Galicia, no el PDF original.",
        )
        st.caption("Excel del banco, mismo período.")
    with c_sigma:
        archivo_sigma = st.file_uploader(
            "3. Clientes SIGMA (recomendado)", type=["xlsx"], key="sigma_uploader",
            help="Padrón de clientes SIGMA con Cuenta, Nombre, CUIT y Comercio.",
        )
        st.caption("Vincula CUIT con código contable.")

st.info("Los archivos se analizan en esta sesión. SIGMA permite identificar a los clientes por CUIT y código; "
        "los cargos bancarios se verifican por separado.")
with st.expander("Opciones avanzadas · Relaciones de pagadores y base de clientes", expanded=False):
    archivo_relaciones = st.file_uploader(
        "Relaciones de pagadores anteriores (CSV, opcional)",
        type=["csv"], key="relaciones_uploader",
    )
    if persistencia.configurada():
        st.success("Base PostgreSQL permanente configurada.")
    else:
        st.caption("Sin PostgreSQL, el listado SIGMA debe cargarse en cada nueva sesión. "
                   "La configuración de DATABASE_URL se explica en el README.")
    st.caption("Los cruces de identidad ambiguos nunca se validan automáticamente.")

# El padrón se carga una sola vez por ejecución y no se almacena en archivos locales.
padron = None
if archivo_sigma is not None:
    try:
        padron = leer_sigma(archivo_sigma.getvalue())
    except ArchivoInvalido as err:
        st.error(f"El archivo SIGMA no se pudo utilizar: {err}")
        st.stop()
    except Exception as err:
        st.error(f"No se pudo abrir SIGMA: {err}")
        st.stop()
elif persistencia.configurada():
    try:
        guardado = persistencia.cargar_padron()
        padron = None if guardado.empty else guardado
    except Exception as err:
        st.warning(f"No se pudo consultar la base permanente: {err}. Podés subir el Excel SIGMA manualmente.")

if "relaciones_pagador" not in st.session_state:
    st.session_state["relaciones_pagador"] = []
    if persistencia.configurada():
        try:
            st.session_state["relaciones_pagador"] = persistencia.cargar_relaciones()
        except Exception as err:
            st.warning(f"No fue posible leer las relaciones guardadas: {err}")

if archivo_relaciones is not None:
    csv_bytes = archivo_relaciones.getvalue()
    csv_hash = hashlib.sha256(csv_bytes).hexdigest()
    if st.session_state.get("relaciones_hash") != csv_hash:
        try:
            importadas = leer_relaciones_csv(csv_bytes)
            existentes = st.session_state["relaciones_pagador"]
            ya = {(x["cuit_pagador"], x["codigo_cliente"]) for x in existentes}
            for r in importadas:
                k = (r["cuit_pagador"], r["codigo_cliente"])
                if k not in ya:
                    existentes.append(r)
                    ya.add(k)
            st.session_state["relaciones_hash"] = csv_hash
        except ArchivoInvalido as err:
            st.error(f"Relaciones anteriores: {err}")

if padron is not None:
    stats_sigma = resumen_sigma(padron)
    st.success(f"Listado SIGMA: {stats_sigma['registros']:,} registros · "
               f"{stats_sigma['cuit_validos']:,} CUIT válidos".replace(",", "."))
    if persistencia.configurada() and archivo_sigma is not None:
        with st.expander("Guardar listado SIGMA en la base permanente"):
            if st.button("Guardar / actualizar base permanente SIGMA"):
                try:
                    n = persistencia.guardar_padron(padron)
                    st.success(f"Se guardaron {n} clientes. La importación reemplaza el padrón anterior.")
                except Exception as err:
                    st.error(f"No se guardó la base: {err}")
elif archivo_mayor is not None and archivo_banco is not None:
    st.warning("Sin SIGMA se utilizan las reglas conservadoras de coincidencia por nombres. "
               "Podés cargar SIGMA para mejorar la identificación.")

if not archivo_mayor or not archivo_banco:
    st.info("Para comenzar, cargá arriba el **mayor contable** y el **resumen Galicia procesado** del mismo mes. Sumá SIGMA para identificar a los clientes por CUIT y código.")
    st.markdown("""
**Qué revisa esta versión:** coincidencias 1 a 1 por fecha, importe y sentido; coincidencias
que requieren revisión; movimientos sin correspondencia; cargos bancarios por tipo y por día;
control de saldos y exportación a Excel. Los asientos de pase de gastos se seleccionan manualmente.
""")
    st.markdown('<div class="aie-footer">Herramienta para uso interno AIE - Developers Alfonso Alderete -</div>', unsafe_allow_html=True)
    st.stop()

contenido_m = archivo_mayor.getvalue()
contenido_b = archivo_banco.getvalue()
huella_sigma = (padron[["codigo", "nombre", "cuit"]].to_csv(index=False).encode("utf-8")
                if padron is not None else b"SIN-SIGMA")
llave = hashlib.sha256(contenido_m + b":" + contenido_b + b":" + huella_sigma).hexdigest()[:20]
if st.session_state.get("llave_observaciones") != llave:
    st.session_state["llave_observaciones"] = llave
    st.session_state["observaciones_confirmadas"] = {}

try:
    mayor, saldos_m = leer_mayor(contenido_m)
    banco, saldos_b = leer_banco(contenido_b)
    periodo = validar_periodo(mayor, banco)
    if padron is not None:
        mayor, banco = enriquecer_movimientos(
            mayor, banco, padron,
            st.session_state.get("relaciones_pagador", []),
            st.session_state.get("observaciones_confirmadas", {}),
        )
except ArchivoInvalido as err:
    st.error(str(err))
    st.stop()
except Exception as err:
    st.error(f"No se pudieron preparar los archivos. Revisá su estructura: {err}")
    st.stop()

if saldos_m["control"] != 0 or saldos_b["control"] != 0:
    st.error("Inconsistencia aritmética: los saldos de los archivos no coinciden con sus movimientos. "
             f"Banco: {moneda(saldos_b['control'])}; mayor: {moneda(saldos_m['control'])}. "
             "Se interrumpió la conciliación para evitar resultados engañosos.")
    st.stop()

if st.session_state.get("llave_archivos") != llave:
    st.session_state["llave_archivos"] = llave
    st.session_state["aprobaciones_manuales"] = []
    st.session_state["pase_mayor"] = [m["id"] for _, m in mayor.iterrows() if sugerido_como_pase(m)]
    st.session_state["categorias_pase"] = list(CATEGORIAS_GASTOS)
    st.session_state["procesado"] = False

st.success(f"Archivos validados · Período **{periodo}** · Banco: {len(banco):,} movimientos · Mayor: {len(mayor):,} movimientos".replace(",", "."))
if padron is not None:
    datos_sig = resumen_sigma(padron)
    st.markdown("#### Identificación de clientes por SIGMA")
    c_s1, c_s2, c_s3, c_s4 = st.columns(4)
    c_s1.metric("Clientes importados", f"{datos_sig['registros']:,}".replace(",", "."))
    c_s2.metric("CUIT/CUIL válidos", f"{datos_sig['cuit_validos']:,}".replace(",", "."))
    c_s3.metric("CUIT compartidos", datos_sig["cuit_compartidos"])
    c_s4.metric("Asientos identificados SIGMA", int(mayor["sigma_estado_mayor"].eq("Identificado").sum()))
    exactos_obs = mayor.loc[mayor["sigma_fuente_mayor"].str.startswith("Observación", na=False)].copy()
    pendientes_obs = mayor.loc[mayor["sigma_estado_mayor"].eq("Observación para revisar")].copy()
    ambiguos_obs = mayor.loc[mayor["sigma_estado_mayor"].eq("Observación ambigua")].copy()
    st.caption(f"Identificados por observación CCPC / CHESS: **{len(exactos_obs)}** · "
               f"Con posible error de escritura para revisar: **{len(pendientes_obs)}** · "
               f"Ambiguos: **{len(ambiguos_obs)}**. No se valida automáticamente ningún cruce 1 a 1 solo por apellido.")
    with st.expander("Identificación de asientos CHESS por observación · Revisar sugerencias", expanded=not pendientes_obs.empty):
        st.markdown("El mayor puede tener asientos **CCPC / asiento chess** sin `Cuenta Asociada`, "
                    "pero con el cliente escrito en `Observacion`, por ejemplo `transf pietrani 19-10`. "
                    "Si el apellido es único y exacto en SIGMA, se usa para el **control de totales por cliente**, "
                    "sin dar por conciliado el movimiento individual. Los nombres aproximados necesitan confirmación.")
        if not exactos_obs.empty:
            st.markdown("**Identificados por apellido exacto en observación**")
            vista_exactos = exactos_obs.copy()
            vista_exactos["Importe $"] = vista_exactos["monto"] / 100
            ver_tabla(vista_exactos.rename(columns={"fila_excel": "Fila mayor", "fecha_op": "Fecha",
                   "observacion": "Observación", "sigma_nombre_mayor": "Cliente SIGMA",
                   "sigma_codigo_mayor": "Código SIGMA", "sigma_fuente_mayor": "Fuente"})[
                   ["Fila mayor", "Fecha", "Observación", "Cliente SIGMA", "Código SIGMA", "Importe $", "Fuente"]],
                   "Sin asientos identificados por observación exacta.")
        if not pendientes_obs.empty:
            st.markdown("**Posibles clientes por nombre parecido (no imputados todavía)**")
            pendientes_obs["Importe $"] = pendientes_obs["monto"] / 100
            ver_tabla(pendientes_obs.rename(columns={"fila_excel": "Fila mayor", "fecha_op": "Fecha",
                     "observacion": "Observación", "sigma_nombre_sugerido_mayor": "Cliente sugerido",
                     "sigma_motivo_sugerencia_mayor": "Motivo"})[
                     ["Fila mayor", "Fecha", "Observación", "Cliente sugerido", "Motivo", "Importe $"]],
                     "No hay apellidos parecidos pendientes.")
            etiquetas_obs = {str(m["id"]): (f"Fila {m['fila_excel']} · {m['observacion']} → "
                                  f"{m['sigma_nombre_sugerido_mayor']} · {moneda(int(m['monto']))}")
                             for _, m in pendientes_obs.iterrows()}
            elegidos_obs = st.multiselect("Asientos cuya identidad verificaste (podés seleccionar varios)",
                                           options=list(etiquetas_obs),
                                           format_func=lambda x: etiquetas_obs[x], key=f"asientos_observacion_revisados_{llave}_{len(st.session_state['observaciones_confirmadas'])}")
            if st.button(f"Confirmar {len(elegidos_obs)} asociación(es) de cliente",
                         disabled=not elegidos_obs, key="confirmar_identidad_observacion"):
                nuevos = dict(st.session_state["observaciones_confirmadas"])
                for _, m in pendientes_obs.loc[pendientes_obs["id"].isin(elegidos_obs)].iterrows():
                    nuevos[str(m["id"])] = str(m["sigma_codigo_sugerido_mayor"])
                st.session_state["observaciones_confirmadas"] = nuevos
                st.rerun()
        if not ambiguos_obs.empty:
            st.warning(f"{len(ambiguos_obs)} asiento(s) con apellidos ambiguos. No se asociaron a ninguna cuenta.")
            ver_tabla(ambiguos_obs[["fila_excel", "observacion", "sigma_motivo_sugerencia_mayor"]],
                      "Sin observaciones ambiguas.")
    st.caption("Los CUIT compartidos, códigos duplicados y pagos por terceros no habilitan conciliación automática.")

with st.expander("Control opcional · Identificar el pase global de gastos bancarios", expanded=False):
    st.markdown("**¿Qué significa 'pase de gastos'?** Es un asiento del mayor que agrupa varios débitos "
                "del banco (comisiones, SIRCREB, percepciones, impuestos, IVA, etc.). Por ejemplo: "
                "el banco puede tener 40 cargos por $ 250.000,00 y el mayor un solo asiento "
                "de gasto bancario por $ 250.000,00. Seleccioná **ese asiento** del mayor para comparar.")
    st.caption("Si aún no se registró el asiento o no sabés cuál es, dejá esta opción vacía: "
               "el resumen mostrará los cargos del banco como pendientes de comparar, NO como error contable confirmado.")
    st.warning("No seleccionar comprobantes `GAST` por el solo hecho de llamarse así: pueden ser viáticos, proveedores u otros gastos ajenos al banco.")
    candidatos_credito = mayor.loc[mayor["monto"] < 0].copy()
    etiquetas = {}
    for _, m in candidatos_credito.iterrows():
        etiquetas[m["id"]] = (f"Fila {int(m['fila_excel'])} · {m['fecha_op'].strftime('%d/%m')} · "
                              f"{moneda(-int(m['monto']))} · {m['comprobante']} · "
                              f"{(m['concepto'] + ' ' + m['observacion'])[:90]}")
    st.multiselect(
        "Asientos del mayor correspondientes a gastos, impuestos y retenciones bancarias",
        options=list(etiquetas), format_func=lambda id_: etiquetas[id_],
        key="pase_mayor", help="Solo líneas de Haber; se toma su importe neto (con signo).",
        placeholder="Buscá por número de fila, fecha, importe o descripción",
    )
    st.caption(f"Asientos elegidos: {len(st.session_state['pase_mayor'])}. "
               "Elegí solamente los que integran los cargos bancarios de ese período.")
    st.multiselect(
        "Conceptos bancarios que integran ese pase",
        options=list(CATEGORIAS_GASTOS), key="categorias_pase",
        help="Podés excluir SIRCREB o impuestos si el estudio los contabiliza mediante otro asiento. "
             "La tabla de detalle bancario siempre conserva todos los conceptos.",
    )

if st.button("Procesar / actualizar conciliación", type="primary", icon="🔎"):
    st.session_state["procesado"] = True

if not st.session_state.get("procesado"):
    st.markdown("Verificá los conceptos del pase (si corresponde) y seleccioná **Procesar / actualizar conciliación**.")
    st.markdown('<div class="aie-footer">Herramienta para uso interno AIE - Developers Alfonso Alderete -</div>', unsafe_allow_html=True)
    st.stop()

resultado = conciliar(
    mayor, banco,
    confirmados=st.session_state["aprobaciones_manuales"],
    ids_pase=set(st.session_state["pase_mayor"]),
)
gastos = analizar_gastos(resultado, set(st.session_state["pase_mayor"]), set(st.session_state["categorias_pase"]))
diferencias = analizar_diferencias_clientes(mayor, banco)

delta_inicio = saldos_m["inicial"] - saldos_b["inicial"]
delta_fin = saldos_m["final"] - saldos_b["final"]
variacion = delta_fin - delta_inicio
delta_movimientos = saldos_m["movimientos"] - saldos_b["movimientos"]

resumen_general = pd.DataFrame([
    {"Concepto": "Saldo inicial", "Banco Galicia $": saldos_b["inicial"] / 100,
     "Mayor contable $": saldos_m["inicial"] / 100, "Diferencia $": delta_inicio / 100},
    {"Concepto": "Movimientos netos del período", "Banco Galicia $": saldos_b["movimientos"] / 100,
     "Mayor contable $": saldos_m["movimientos"] / 100, "Diferencia $": delta_movimientos / 100},
    {"Concepto": "Saldo final", "Banco Galicia $": saldos_b["final"] / 100,
     "Mayor contable $": saldos_m["final"] / 100, "Diferencia $": delta_fin / 100},
])

p_resumen, p0, p1, p2, p3, p4, p5, p6 = st.tabs([
    "Resumen inicial", "Diferencias por cliente", "Conciliación", "Validación rápida", "Gastos bancarios", "Saldos", "Exportación", "Clientes SIGMA"
])

with p_resumen:
    st.markdown("## Resumen inicial · Diferencia entre mayor y banco")
    st.caption("Esta es la primera pantalla para ver rápidamente cuánto difiere el mayor contable respecto del resumen bancario, antes de entrar al detalle.")
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Saldo final banco", moneda(saldos_b["final"]))
    k2.metric("Saldo final mayor", moneda(saldos_m["final"]))
    k3.metric("Diferencia saldo final", moneda(delta_fin), help="Saldo final del mayor menos saldo final del banco.")
    k4.metric("Diferencia generada en el período", moneda(variacion), help="Diferencia final menos diferencia inicial.")

    m1, m2, m3 = st.columns(3)
    m1.metric("Movimientos netos banco", moneda(saldos_b["movimientos"]))
    m2.metric("Movimientos netos mayor", moneda(saldos_m["movimientos"]))
    m3.metric("Diferencia de movimientos netos", moneda(delta_movimientos))

    if diferencias["disponible"]:
        d1, d2, d3, d4 = st.columns(4)
        d1.metric("Banco · clientes identificados", moneda(diferencias["total_banco"]))
        d2.metric("Mayor · clientes identificados", moneda(diferencias["total_mayor"]))
        d3.metric("Diferencia neta identificada", moneda(diferencias["total_banco"] - diferencias["total_mayor"]))
        d4.metric("Clientes con diferencia", diferencias["con_diferencias"])

    if variacion == 0:
        st.success("Durante el período, el movimiento neto del mayor coincide con el del banco. Si igual existe diferencia final, probablemente provenga de partidas anteriores.")
    else:
        st.warning("El mayor y el banco no se movieron igual en el período. La diferencia generada en el mes requiere revisión.")

    st.markdown("### Comparación de saldos y movimientos")
    st.dataframe(
        resumen_general.style.format({
            "Banco Galicia $": lambda v: moneda(int(round(v * 100))),
            "Mayor contable $": lambda v: moneda(int(round(v * 100))),
            "Diferencia $": lambda v: moneda(int(round(v * 100))),
        }),
        use_container_width=True,
        hide_index=True,
    )
    st.caption("Todos los importes de la columna Diferencia se calculan como mayor contable menos banco. "
               "Una diferencia de saldos no demuestra por sí sola un error: puede haber partidas pendientes de otros meses.")

    st.markdown("### Los 10 clientes con mayores diferencias")
    if diferencias["disponible"] and not diferencias["por_cliente"].empty:
        top_diff = diferencias["por_cliente"].loc[
            diferencias["por_cliente"]["Diferencia $"] != 0
        ].head(10).copy()
        if top_diff.empty:
            st.success("No hay diferencias de importes por cliente en los movimientos identificados con SIGMA.")
        else:
            cols_top = ["Código SIGMA", "Cliente", "Banco $", "Mayor $", "Diferencia $", "Resultado"]
            st.dataframe(
                top_diff[cols_top].style.format({
                    "Banco $": lambda v: moneda(int(round(v * 100))),
                    "Mayor $": lambda v: moneda(int(round(v * 100))),
                    "Diferencia $": lambda v: moneda(int(round(v * 100))),
                }),
                use_container_width=True,
                hide_index=True,
                height=min(420, max(180, 37 * (len(top_diff) + 1))),
            )
            st.caption("Ordenados por monto absoluto de la diferencia; el desglose completo está en 'Diferencias por cliente'.")
    else:
        st.info("Cargá el listado SIGMA para ver qué clientes tienen las mayores diferencias.")

    st.markdown("### Control de gastos bancarios")
    if gastos["imputado"]:
        st.info(f"Cargos seleccionados en el banco: **{moneda(gastos['total_b'])}** · "
                f"Asientos seleccionados en el mayor: **{moneda(gastos['total_m'])}** · "
                f"Diferencia: **{moneda(gastos['diferencia'])}**. "
                "El resultado depende de los conceptos y asientos que seleccionaste.")
    else:
        st.info(f"**Cargos y retenciones detectados en Galicia: {moneda(gastos['total_todos_cargos'])}.** "
                "Todavía no se indicó qué asiento del mayor agrupa esos cargos. "
                "Para comprobar si coinciden, abrí arriba **'Control opcional · Identificar el pase global de gastos bancarios'** "
                "y elegí el asiento correspondiente. Si no existe, dejalo sin seleccionar. "
                "**Esto no significa que la diferencia sea un gasto sin contabilizar.**")

    st.markdown("### Estado de las coincidencias")
    r1, r2, r3, r4 = st.columns(4)
    r1.metric("Conciliados verificados", len(resultado["conciliados"]))
    r2.metric("Candidatos únicos para revisar", len(resultado["posibles"]))
    r3.metric("Cruces ambiguos", len(resultado["ambiguos"]))
    r4.metric("Sin contraparte", len(resultado["solo_banco"]) + len(resultado["solo_mayor"]))

    st.caption("Este resumen no reemplaza la conciliación detallada. Sirve para ver enseguida si la diferencia principal está en saldos, en movimientos del período, en clientes identificados o en el pase de gastos.")

with p0:
    st.markdown("#### Dónde están las diferencias de importes")
    if not diferencias["disponible"]:
        st.info("Para comparar importes por cliente, cargá el listado SIGMA. Sin SIGMA sigue disponible la conciliación habitual.")
    else:
        st.caption("Compara los créditos bancarios identificados por CUIT con los débitos del mayor identificados por código SIGMA, agrupados por cliente. Los importes pueden corresponder a varios movimientos.")
        t1, t2, t3, t4 = st.columns(4)
        t1.metric("Banco · clientes identificados", moneda(diferencias["total_banco"]))
        t2.metric("Mayor · clientes identificados", moneda(diferencias["total_mayor"]))
        t3.metric("Diferencia neta identificada", moneda(diferencias["total_banco"] - diferencias["total_mayor"]))
        t4.metric("Clientes con importes distintos", diferencias["con_diferencias"])
        st.caption("Sin cliente SIGMA unívoco: créditos bancarios " + moneda(diferencias["sin_identificar_banco"]) + " · débitos del mayor " + moneda(diferencias["sin_identificar_mayor"]) + ". Esos importes quedan fuera de la comparación por cliente.")
        st.info("IMPORTANTE: que el total de un cliente coincida no significa que cada movimiento esté conciliado. Las diferencias por día pueden obedecer a distintas fechas de registración.")
        vista_agrupada = st.radio("Agrupar la comparación", ["Por cliente (mes completo)", "Por cliente y día"], horizontal=True)
        solo_distintos = st.checkbox("Mostrar solamente importes con diferencia", value=True, key="solo_distintos")
        filtro_texto = st.text_input("Buscar cliente o código SIGMA", placeholder="Código, nombre o parte del nombre", key="filtro_diferencia")
        tabla_base = diferencias["por_cliente"] if vista_agrupada == "Por cliente (mes completo)" else diferencias["por_dia"]
        tabla_filtrada = tabla_base.copy()
        if solo_distintos:
            tabla_filtrada = tabla_filtrada.loc[tabla_filtrada["Diferencia $"] != 0].copy()
        if filtro_texto.strip():
            filtro = filtro_texto.strip()
            tabla_filtrada = tabla_filtrada.loc[
                tabla_filtrada["Código SIGMA"].astype(str).str.contains(filtro, case=False, regex=False) |
                tabla_filtrada["Cliente"].astype(str).str.contains(filtro, case=False, regex=False)
            ].copy()
        st.caption(f"{len(tabla_filtrada):,} registros visibles".replace(",", "."))
        if tabla_filtrada.empty:
            st.success("No hay diferencias de importes con los filtros actuales.")
        else:
            st.dataframe(tabla_filtrada.style.format({
                "Banco $": lambda v: moneda(int(round(v * 100))),
                "Mayor $": lambda v: moneda(int(round(v * 100))),
                "Diferencia $": lambda v: moneda(int(round(v * 100))),
            }), use_container_width=True, hide_index=True, height=min(530, max(180, 37 * (len(tabla_filtrada) + 1))))
        if not diferencias["por_cliente"].empty:
            st.divider()
            st.markdown("#### Consultar los movimientos de un cliente")
            opciones_cliente = diferencias["por_cliente"].loc[diferencias["por_cliente"]["Diferencia $"] != 0]
            if opciones_cliente.empty:
                opciones_cliente = diferencias["por_cliente"]
            codigos_opciones = opciones_cliente["Código SIGMA"].tolist()
            etiquetas_codigos = dict(zip(opciones_cliente["Código SIGMA"], opciones_cliente["Cliente"]))
            codigo_seleccionado = st.selectbox("Cliente", options=codigos_opciones,
                                               format_func=lambda c: f"{c} · {etiquetas_codigos.get(c, '')}",
                                               key="cliente_diferencias")
            detalle_b = banco.loc[(banco["monto"] > 0) & banco["sigma_codigo_banco"].eq(codigo_seleccionado)].copy()
            detalle_m = mayor.loc[(mayor["monto"] > 0) & mayor["sigma_codigo_mayor"].eq(codigo_seleccionado)].copy()
            detalle_b["Importe $"] = detalle_b["monto"] / 100
            detalle_m["Importe $"] = detalle_m["monto"] / 100
            cb, cm = st.columns(2)
            with cb:
                st.markdown(f"**Banco: {moneda(int(detalle_b['monto'].sum()))}**")
                ver_tabla(detalle_b.rename(columns={"fecha_op": "Fecha", "descripcion_banco": "Descripción", "nombre_banco": "Ordenante", "fila_excel": "Fila Excel"})[["Fecha", "Importe $", "Ordenante", "Descripción", "Fila Excel"]], "Sin créditos bancarios identificados para el cliente.")
            with cm:
                st.markdown(f"**Mayor: {moneda(int(detalle_m['monto'].sum()))}**")
                ver_tabla(detalle_m.rename(columns={"fecha_op": "Fecha", "fila_excel": "Fila Excel", "observacion": "Observación", "sigma_fuente_mayor": "Identificado por"})[["Fecha", "Importe $", "Observación", "Asiento", "Identificado por", "Fila Excel"]], "Sin débitos contables identificados para el cliente.")
        with st.expander("Movimientos sin identificación SIGMA (fuera de la comparación)"):
            ver_tabla(diferencias["sin_identificar"], "Todos los movimientos de ingreso/debe están identificados.")
        st.caption("Este tablero es un control por montos. No realiza ni certifica una conciliación automática de movimientos agregados.")

with p1:
    st.markdown("#### Conciliados automáticamente o aprobados")
    ver_tabla(resultado["conciliados"], "No hay coincidencias verificadas con los criterios estrictos.")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### Solo banco")
        ver_tabla(resultado["solo_banco"], "No hay movimientos sin candidato en el banco.")
    with c2:
        st.markdown("#### Solo mayor")
        ver_tabla(resultado["solo_mayor"], "No hay movimientos sin candidato en el mayor.")
    st.info("Los movimientos de cargos y retenciones bancarias se muestran en la pestaña Gastos bancarios; "
            "no se confunden con operaciones de proveedores o cobros.")

with p2:
    st.markdown("#### Validación rápida de candidatos")
    st.caption("Los movimientos seguros siguen conciliándose automáticamente. En esta pantalla podés revisar varios candidatos únicos juntos y confirmar solamente los seleccionados.")
    candidatos_unicos = resultado["posibles"].copy()
    if candidatos_unicos.empty:
        st.success("No quedan candidatos únicos pendientes de revisión.")
    else:
        candidatos_unicos["Conflicto SIGMA"] = candidatos_unicos.apply(conflicto_identidad_en_lote, axis=1)
        elegibles = candidatos_unicos.loc[~candidatos_unicos["Conflicto SIGMA"]].copy()
        rechazados = candidatos_unicos.loc[candidatos_unicos["Conflicto SIGMA"]].copy()
        if not rechazados.empty:
            st.warning(f"{len(rechazados)} cruces tienen CUIT/códigos SIGMA diferentes: no se permite confirmarlos en lote; revisalos individualmente como pagos de terceros.")
        busqueda = st.text_input("Buscar entre candidatos únicos", placeholder="Cliente, ordenante, número de asiento, CUIT...", key="buscar_lote")
        if busqueda.strip():
            campo = elegibles[["Ordenante banco", "Cuenta asociada", "CUIT/CUIL banco", "Código cuenta mayor", "Asiento"]].fillna("").astype(str).agg(" ".join, axis=1)
            elegibles = elegibles.loc[campo.str.contains(busqueda.strip(), case=False, regex=False)]
        st.caption(f"{len(elegibles)} candidatos únicos visibles · ninguno está confirmado por defecto")
        marcar_visibles = st.checkbox(
            "Marcar en bloque los candidatos visibles que ya revisé",
            value=False, key=f"marcar_visibles_{llave}_{len(st.session_state['aprobaciones_manuales'])}", help="La selección no valida los datos por sí sola. Revisá la tabla antes de confirmar."
        )
        if marcar_visibles:
            st.warning("Esta selección abarca TODOS los candidatos únicos visibles, pero no certifica su identidad. "
                       "Confirmá solamente cuando hayas revisado que las operaciones corresponden.")
        if not elegibles.empty:
            tabla_lote = elegibles[["Fila banco", "Fecha banco", "Ordenante banco", "CUIT/CUIL banco", "Fila mayor", "Fecha mayor", "Cuenta asociada", "Asiento", "Importe $", "Motivo", "ID banco", "ID mayor"]].copy()
            tabla_lote.insert(0, "Confirmar", marcar_visibles)
            tabla_lote = preparar_tabla_texto_seguro(tabla_lote, mantener_booleanos=("Confirmar",))
            try:
                editada = st.data_editor(tabla_lote, hide_index=True, use_container_width=True,
                column_order=["Confirmar", "Fecha banco", "Ordenante banco", "CUIT/CUIL banco", "Fecha mayor", "Cuenta asociada", "Asiento", "Importe $", "Motivo", "Fila banco", "Fila mayor"],
                disabled=[c for c in tabla_lote.columns if c != "Confirmar"],
                column_config={"Confirmar": st.column_config.CheckboxColumn("Validar", help="Seleccionar solo después de revisar la coincidencia")},
                key=f"lote_{llave}_{len(st.session_state['aprobaciones_manuales'])}_{int(marcar_visibles)}")
            except Exception:
                st.warning("La tabla editable no está disponible en este navegador. "
                           "Podés validar los candidatos únicos desde esta lista alternativa.")
                opciones_lote = list(range(len(tabla_lote)))
                seleccion_lote = st.multiselect(
                    "Seleccionar coincidencias verificadas",
                    options=opciones_lote,
                    format_func=lambda i: (
                        f"Banco fila {tabla_lote.iloc[i]['Fila banco']} → "
                        f"Mayor fila {tabla_lote.iloc[i]['Fila mayor']} · "
                        f"{tabla_lote.iloc[i]['Importe $']}"
                    ), key=f"lote_alternativo_{llave}",
                )
                editada = tabla_lote.copy()
                editada["Confirmar"] = [i in seleccion_lote for i in opciones_lote]
            elegidas = editada.loc[editada["Confirmar"] == True]
            confirmacion_lote = st.checkbox(
                "Verifiqué las operaciones seleccionadas y autorizo su vinculación contable",
                value=False, key=f"confirmacion_revision_lote_{llave}_{len(st.session_state['aprobaciones_manuales'])}"
            )
            if st.button(f"Confirmar {len(elegidas)} coincidencia(s) seleccionada(s)",
                         disabled=elegidas.empty or not confirmacion_lote, type="primary", key="confirmar_lote"):
                actuales = list(st.session_state["aprobaciones_manuales"])
                nuevas = list(zip(elegidas["ID banco"], elegidas["ID mayor"]))
                # Los candidatos únicos no comparten ID; segunda validación por seguridad.
                ids_b = [b for b, _ in nuevas]
                ids_m = [m for _, m in nuevas]
                if len(ids_b) != len(set(ids_b)) or len(ids_m) != len(set(ids_m)):
                    st.error("Hay IDs repetidos en la selección. No se aplicó ninguna confirmación.")
                else:
                    st.session_state["aprobaciones_manuales"] = actuales + [x for x in nuevas if x not in actuales]
                    st.rerun()
        with st.expander("Ver candidatos únicos con conflicto SIGMA"):
            ver_tabla(rechazados, "Sin conflictos SIGMA entre los candidatos únicos.")

    with st.expander("Casos ambiguos y pagos de terceros · Revisión individual"):
        st.caption("Un monto duplicado o un pagador diferente no se valida en bloque. Podés confirmarlo individualmente si verificás la documentación.")
        ver_tabla(resultado["ambiguos"], "No hay candidatos ambiguos.")
        candidatos = resultado["candidatos"]
        if not candidatos.empty:
            opciones = list(candidatos.index)
            def describir_candidato(i: int) -> str:
                r = candidatos.loc[i]
                return (f"Banco fila {r['Fila banco']} → Mayor fila {r['Fila mayor']} | "
                        f"{moneda(int(round(float(r['Importe $']) * 100)))} | "
                        f"{str(r['Ordenante banco'])[:30]}")
            fila_elegida = st.selectbox("Operación para validar excepcionalmente", options=opciones, format_func=describir_candidato)
            registro = candidatos.loc[fila_elegida]
            st.caption(f"**Motivo de revisión:** {registro['Motivo']}")
            vincular_tercero = False
            if padron is not None and cuit_valido(registro.get("CUIT/CUIL banco", "")) and str(registro.get("Código cuenta mayor", "")):
                vincular_tercero = st.checkbox(
                    "Recordar este pagador como posible tercero del cliente SIGMA para próximos períodos "
                    "(solo sugerencia, nunca conciliación automática)", value=False)
            if st.button("Confirmar caso excepcional", icon="✅"):
                pareja = (registro["ID banco"], registro["ID mayor"])
                st.session_state["aprobaciones_manuales"].append(pareja)
                if vincular_tercero:
                    nuevo = {"cuit_pagador": str(registro["CUIT/CUIL banco"]),
                             "codigo_cliente": codigo_cliente(registro["Código cuenta mayor"]),
                             "origen": f"Validado manualmente en {periodo}"}
                    if nuevo["codigo_cliente"] in set(padron["codigo"]):
                        existentes = st.session_state["relaciones_pagador"]
                        if not any(x["cuit_pagador"] == nuevo["cuit_pagador"] and
                                   x["codigo_cliente"] == nuevo["codigo_cliente"] for x in existentes):
                            existentes.append(nuevo)
                            if persistencia.configurada():
                                try:
                                    persistencia.guardar_relacion(nuevo["cuit_pagador"], nuevo["codigo_cliente"])
                                except Exception as err:
                                    st.error(f"Coincidencia confirmada, pero no se guardó la relación permanente: {err}")
                st.rerun()
    if st.session_state["aprobaciones_manuales"]:
        st.caption(f"Validaciones manuales aceptadas: {len(resultado['aprobaciones_aceptadas'])}")
        if st.button("Deshacer la última confirmación", icon="↩️"):
            st.session_state["aprobaciones_manuales"].pop()
            st.rerun()

with p3:
    st.markdown("#### Comparación del pase global de gastos y retenciones")
    e1, e2, e3 = st.columns(3)
    e1.metric("Banco (conceptos incluidos)", moneda(gastos["total_b"]))
    e2.metric("Mayor (pases seleccionados)", moneda(gastos["total_m"]))
    e3.metric("Diferencia", moneda(gastos["diferencia"]) if gastos["imputado"] else "Sin pase elegido")
    if not gastos["imputado"]:
        st.warning("No se seleccionaron asientos del mayor para este control. "
                   "El total del banco está calculado, pero no corresponde interpretar aún una diferencia como error.")
    else:
        if gastos["diferencia"] == 0:
            st.success("La suma de conceptos seleccionados coincide exactamente con los pases del mayor.")
        else:
            st.warning("El pase no coincide con los conceptos bancarios seleccionados. "
                       "Revisá qué categorías integran el asiento y si existen otros pases.")
    st.caption(f"Total neto de todas las categorías bancarias identificadas: {moneda(gastos['total_todos_cargos'])}. "
               "Devoluciones o ajustes positivos reducen el importe neto.")
    st.markdown("#### Desglose por tipo de cargo")
    ver_tabla(gastos["por_categoria"], "No se detectaron conceptos bancarios de gastos o retenciones.")
    st.markdown("#### Desglose diario de los conceptos incluidos")
    ver_tabla(gastos["por_dia"], "No hay datos con las categorías seleccionadas.")
    st.markdown("#### Asientos del mayor elegidos para el pase")
    ver_tabla(gastos["detalle_mayor"], "No se seleccionaron asientos de pase.")
    with st.expander("Ver cada movimiento bancario clasificado como cargo, impuesto o retención"):
        ver_tabla(resultado["gastos_banco"], "No hay cargos clasificados.")
    st.caption("SIRCREB, impuesto a los débitos/créditos y percepciones pueden corresponder a "
               "cuentas contables distintas. El total agrupado es un control, no una asignación automática.")

with p4:
    st.markdown("#### Evolución de saldos")
    tabla_saldos = pd.DataFrame([
        {"Origen": "Banco Galicia", "Saldo inicial $": saldos_b["inicial"] / 100,
         "Movimiento neto $": saldos_b["movimientos"] / 100, "Saldo final $": saldos_b["final"] / 100,
         "Error de cálculo $": saldos_b["control"] / 100},
        {"Origen": "Mayor contable", "Saldo inicial $": saldos_m["inicial"] / 100,
         "Movimiento neto $": saldos_m["movimientos"] / 100, "Saldo final $": saldos_m["final"] / 100,
         "Error de cálculo $": saldos_m["control"] / 100},
    ])
    ver_tabla(tabla_saldos, "No hay saldos disponibles.")
    d_ini = saldos_m["inicial"] - saldos_b["inicial"]
    d_fin = saldos_m["final"] - saldos_b["final"]
    t1, t2, t3 = st.columns(3)
    t1.metric("Diferencia inicial (mayor − banco)", moneda(d_ini))
    t2.metric("Diferencia final (mayor − banco)", moneda(d_fin))
    t3.metric("Variación durante el período", moneda(d_fin - d_ini))
    st.info("La diferencia final no es por sí sola un error: puede incluir cheques, depósitos en tránsito "
            "y partidas pendientes de meses anteriores. Los saldos se verifican aritméticamente, "
            "pero el módulo 1 a 1 no cierra automáticamente todas las partidas conciliatorias.")

with p5:
    st.markdown("#### Descargar archivo Excel de control")
    st.markdown("Incluye resumen, saldos, conciliados, pendientes, cargos bancarios, "
                "pase contable, identificación SIGMA y padrón con errores de CUIT.")
    archivo_resultados = generar_excel(resultado, gastos, saldos_m, saldos_b, periodo,
                                     padron=padron, relaciones=st.session_state.get("relaciones_pagador", []),
                                     diferencias_clientes=diferencias)
    st.download_button(
        "Descargar conciliación en Excel", archivo_resultados,
        file_name=f"Control_Conciliacion_Pastor_Galicia_{periodo.replace('/', '-')}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary", icon="📥",
    )
    st.caption("La exportación incluye las filas de origen para verificar cada movimiento contra ambos Excel.")

with p6:
    st.markdown("#### Base maestra de clientes SIGMA")
    if padron is None:
        st.info("Subí el archivo de clientes SIGMA en el panel lateral para habilitar esta identificación.")
    else:
        c_1, c_2, c_3 = st.columns(3)
        c_1.metric("CUIT inválidos", datos_sig["cuit_invalidos"])
        c_2.metric("Sin CUIT", datos_sig["sin_cuit"])
        c_3.metric("Códigos repetidos", datos_sig["codigos_repetidos"])
        st.markdown("**Clientes con CUIT válido único**")
        ver_tabla(padron.loc[padron.estado == "CUIT válido único", ["codigo", "nombre", "cuit", "comercio", "fila_sigma"]],
                  "No hay clientes con CUIT válido único.")
        st.markdown("**Inconsistencias para depurar en SIGMA**")
        ver_tabla(padron.loc[padron.estado != "CUIT válido único", ["codigo", "nombre", "cuit", "estado", "fila_sigma"]],
                  "No se detectaron inconsistencias.")
        st.markdown("**Relaciones de pagadores confirmadas (solo sugerencias futuras)**")
        relaciones_actuales = st.session_state.get("relaciones_pagador", [])
        ver_tabla(pd.DataFrame(relaciones_actuales),
                  "Todavía no hay relaciones de pagadores confirmadas.")
        if relaciones_actuales:
            datos_relaciones = pd.DataFrame(relaciones_actuales).to_csv(index=False).encode("utf-8-sig")
            st.download_button("Descargar relaciones para otros períodos (CSV)",
                               datos_relaciones, file_name="Relaciones_pagadores_SIGMA.csv",
                               mime="text/csv")
        if not persistencia.configurada():
            st.warning("La base SIGMA y las relaciones aprendidas solo duran esta sesión. "
                       "Configurá DATABASE_URL en Streamlit Secrets para conservarlas entre meses y dispositivos.")

st.markdown('<div class="aie-footer">Herramienta para uso interno AIE - Developers Alfonso Alderete -</div>', unsafe_allow_html=True)
