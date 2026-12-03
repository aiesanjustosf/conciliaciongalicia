"""Reporte descargable en memoria con trazabilidad por fila de origen."""
from __future__ import annotations
from io import BytesIO
import pandas as pd
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter


def _exportable(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame({"Información": ["Sin movimientos en esta categoría"]})
    df = df.copy()
    # Evita que un texto importado se ejecute como fórmula en Excel.
    for columna in df.select_dtypes(include=["object", "string"]).columns:
        df[columna] = df[columna].map(lambda x: "'" + x if isinstance(x, str) and x.lstrip().startswith(("=", "+", "@")) else x)
    return df


def generar_excel(result: dict, gastos: dict, saldos_m: dict, saldos_b: dict, periodo: str,
                  padron: pd.DataFrame | None = None, relaciones: list[dict] | None = None,
                  diferencias_clientes: dict | None = None) -> bytes:
    diferencia_saldos = (saldos_m["final"] - saldos_b["final"]) / 100
    inicial = (saldos_m["inicial"] - saldos_b["inicial"]) / 100
    variacion = diferencia_saldos - inicial
    sigma_c = result["conciliados"]["Motivo"].str.contains("CUIT bancario vinculado por SIGMA", na=False).sum() if not result["conciliados"].empty else 0
    resumen = pd.DataFrame([
        ("Período", periodo),
        ("Conciliaciones automáticas y aprobadas", len(result["conciliados"])),
        ("Conciliadas automáticamente por CUIT y código SIGMA", int(sigma_c)),
        ("Clientes SIGMA cargados", len(padron) if padron is not None else 0),
        ("Candidatos por revisar", len(result["posibles"])),
        ("Cruces ambiguos", len(result["ambiguos"])),
        ("Solo banco (sin cargos identificados)", len(result["solo_banco"])),
        ("Solo mayor (sin asientos de gastos asignados)", len(result["solo_mayor"])),
        ("Movimientos clasificados como cargos/retenciones bancarias", gastos["cantidad"]),
        ("Cargos y retenciones banco (categorías seleccionadas), neto $", gastos["total_b"] / 100),
        ("Todas las categorías de cargos banco, neto $", gastos["total_todos_cargos"] / 100),
        ("Categorías incluidas en el pase", ", ".join(gastos["categorias_incluidas"])),
        ("Asientos de pase seleccionados, neto $", gastos["total_m"] / 100),
        ("Diferencia cargos vs pase, neto $", gastos["diferencia"] / 100 if gastos["imputado"] else "Sin pases seleccionados"),
        ("Diferencia de saldos iniciales, mayor menos banco $", inicial),
        ("Diferencia de saldos finales, mayor menos banco $", diferencia_saldos),
        ("Variación de la diferencia durante el período $", variacion),
        ("Control aritmético banco, centavos", saldos_b["control"]),
        ("Control aritmético mayor, centavos", saldos_m["control"]),
    ], columns=["Indicador", "Valor"])
    if diferencias_clientes and diferencias_clientes.get("disponible"):
        resumen = pd.concat([resumen, pd.DataFrame([
            ("Diferencias por cliente SIGMA (cantidad)", diferencias_clientes["con_diferencias"]),
            ("Banco identificado SIGMA (créditos) $", diferencias_clientes["total_banco"] / 100),
            ("Mayor identificado SIGMA (Debe) $", diferencias_clientes["total_mayor"] / 100),
            ("Diferencia neta identificada por SIGMA $",
             (diferencias_clientes["total_banco"] - diferencias_clientes["total_mayor"]) / 100),
            ("Banco sin identificación SIGMA (créditos) $", diferencias_clientes["sin_identificar_banco"] / 100),
            ("Mayor sin identificación SIGMA (Debe) $", diferencias_clientes["sin_identificar_mayor"] / 100),
        ], columns=["Indicador", "Valor"])], ignore_index=True)
    saldos = pd.DataFrame([
        ("Banco Galicia", saldos_b["inicial"] / 100, saldos_b["movimientos"] / 100,
         saldos_b["final"] / 100, saldos_b["control"] / 100),
        ("Mayor contable", saldos_m["inicial"] / 100, saldos_m["movimientos"] / 100,
         saldos_m["final"] / 100, saldos_m["control"] / 100),
    ], columns=["Origen", "Saldo inicial $", "Movimientos netos $", "Saldo final $", "Error secuencia $"])
    reglas = pd.DataFrame({"Criterio y alcance": [
        "Cruce automático conservador: fecha exacta, importe exacto en centavos y mismo sentido.",
        "Para conciliar automáticamente se exige un único candidato en cada origen y, si hay SIGMA, identidad por CUIT y código de cuenta.",
        "CUIT repetido entre cuentas, CUIT inválido o código duplicado: jamás se acepta como identificación inequívoca.",
        "Relaciones de pagadores confirmadas en otro período: siempre son sugerencias, nunca conciliación automática.",
        "Nombres del banco pueden estar truncados. Se requieren al menos dos tokens significativos coincidentes.",
        "Si cuenta asociada y ordenante difieren, se marca para revisión aunque coincida observación.",
        "Asientos CCPC / CHESS sin cuenta asociada: observación con apellido exacto único SIGMA permite comparar montos por cliente, NO conciliar 1 a 1 automáticamente.",
        "Un apellido aproximado (posible error ortográfico) solo se propone; requiere aprobación manual para afectar el total por cliente.",
        "Candidatos: importe y sentido exactos, fechas con distancia hasta dos días, sin conciliación automática.",
        "Los cargos bancarios se apartan del cruce 1:1 y se controlan por suma de categorías.",
        "SIRCREB y Ley 25.413 son retenciones/impuestos; no deben confundirse con una comisión comercial.",
        "Los asientos de pase son seleccionados explícitamente por el operador; no se presupone el pase.",
        "El control de saldos no elimina partidas conciliatorias de meses anteriores.",
        "Los datos originales del banco y mayor no se modifican. La fila Excel permite auditoría.",
        "El panel de diferencias por cliente compara importes agrupados del período, no confirma correspondencia de operaciones individuales.",
        "El panel por día puede mostrar diferencias por fechas de acreditación distintas; revisar antes de concluir un error.",
        "Se muestran por separado los ingresos bancarios y débitos del mayor que no cuentan con identificación SIGMA inequívoca.",
        "La validación en bloque solo se ejecuta cuando el operador marca expresamente candidatos únicos sin conflicto de códigos SIGMA.",
        "El reporte es una propuesta de conciliación para revisión contable, no una registración automática.",
    ]})
    datos = {
        "Resumen": resumen,
        "Saldos": saldos,
        "Conciliados": result["conciliados"],
        "Posibles": result["posibles"],
        "Ambiguos": result["ambiguos"],
        "Solo Banco": result["solo_banco"],
        "Solo Mayor": result["solo_mayor"],
        "Cargos Banco": result["gastos_banco"],
        "Cargos x Tipo": gastos["por_categoria"],
        "Cargos x Fecha": gastos["por_dia"],
        "Pase Mayor": gastos["detalle_mayor"],
        "Reglas": reglas,
    }
    if "sigma_fuente_mayor" in result["mayor"].columns:
        todas_obs = result["mayor"].loc[
            result["mayor"]["sigma_fuente_mayor"].str.startswith("Observación", na=False) |
            result["mayor"]["sigma_estado_mayor"].isin(["Observación para revisar", "Observación ambigua"])
        ].copy()
        if not todas_obs.empty:
            todas_obs["Importe $"] = todas_obs["monto"] / 100
            datos["Asientos Observacion"] = todas_obs[["fila_excel", "fecha_op", "comprobante", "concepto",
                     "observacion", "Importe $", "sigma_estado_mayor", "sigma_codigo_mayor", "sigma_nombre_mayor",
                     "sigma_fuente_mayor", "sigma_codigo_sugerido_mayor", "sigma_nombre_sugerido_mayor",
                     "sigma_motivo_sugerencia_mayor"]].rename(columns={
                         "fila_excel":"Fila mayor", "fecha_op":"Fecha", "comprobante":"Comp.",
                         "concepto":"Concepto", "observacion":"Observación", "sigma_estado_mayor":"Estado SIGMA",
                         "sigma_codigo_mayor":"Código SIGMA", "sigma_nombre_mayor":"Cliente SIGMA",
                         "sigma_fuente_mayor":"Origen identificación", "sigma_codigo_sugerido_mayor":"Código sugerido",
                         "sigma_nombre_sugerido_mayor":"Cliente sugerido", "sigma_motivo_sugerencia_mayor":"Motivo sugerencia"})
    if diferencias_clientes and diferencias_clientes.get("disponible"):
        datos["Diferencias Clientes"] = diferencias_clientes["por_cliente"]
        datos["Diferencias Dia"] = diferencias_clientes["por_dia"]
        datos["Sin identificar"] = diferencias_clientes["sin_identificar"]
    if padron is not None:
        datos["Clientes SIGMA"] = padron[["codigo", "nombre", "cuit", "comercio", "estado", "fila_sigma"]].rename(
            columns={"codigo": "Código", "nombre": "Nombre", "cuit": "CUIT/CUIL", "comercio": "Comercio",
                     "estado": "Validación", "fila_sigma": "Fila origen"})
        datos["Problemas SIGMA"] = datos["Clientes SIGMA"].loc[padron["estado"].ne("CUIT válido único").values]
    if relaciones:
        datos["Relac pagadores"] = pd.DataFrame(relaciones)
    destino = BytesIO()
    with pd.ExcelWriter(destino, engine="openpyxl", datetime_format="DD/MM/YYYY", date_format="DD/MM/YYYY") as writer:
        for hoja, df in datos.items():
            _exportable(df).to_excel(writer, sheet_name=hoja, index=False)
            ws = writer.sheets[hoja]
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            ws.row_dimensions[1].height = 27
            for cell in ws[1]:
                cell.fill = PatternFill("solid", fgColor="1A2A44")
                cell.font = Font(name="Aptos", size=10, bold=True, color="FFFFFF")
                cell.alignment = Alignment(vertical="center", wrap_text=True)
            for idx, columna in enumerate(ws.columns, start=1):
                letras = get_column_letter(idx)
                nombres = [str(c.value or "") for c in list(columna)[:250] if c.value is not None]
                ancho = max((len(c) for c in nombres), default=12) + 2
                ws.column_dimensions[letras].width = min(max(ancho, 13), 46)
            for fila in ws.iter_rows(min_row=2):
                for c in fila:
                    if c.data_type == "n":
                        c.number_format = '#,##0.00;[Red](#,##0.00)'
                    if c.data_type == "d":
                        c.number_format = 'DD/MM/YYYY'
    return destino.getvalue()
