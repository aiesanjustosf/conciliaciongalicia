"""Tablero de importes por cliente SIGMA; NO altera el motor de conciliación.

Compara créditos bancarios y débitos del mayor por cliente identificado,
primero por período y opcionalmente por día. Un total igual no prueba que
las operaciones individuales sean las mismas.
"""
from __future__ import annotations

from collections import defaultdict
import pandas as pd

from conciliador import categoria_gasto


COLUMNAS_CLIENTE = [
    "Código SIGMA", "Cliente", "Banco $", "Mayor $", "Diferencia $",
    "Mov. banco", "Mov. mayor", "Resultado",
]
COLUMNAS_DIA = ["Fecha", *COLUMNAS_CLIENTE]


def _vaciar() -> dict:
    return {
        "disponible": False,
        "por_cliente": pd.DataFrame(columns=COLUMNAS_CLIENTE),
        "por_dia": pd.DataFrame(columns=COLUMNAS_DIA),
        "sin_identificar": pd.DataFrame(columns=["Origen", "Fecha", "ID", "Fila Excel", "Importe $", "Motivo", "Descripción"]),
        "total_banco": 0, "total_mayor": 0,
        "sin_identificar_banco": 0, "sin_identificar_mayor": 0,
        "con_diferencias": 0,
    }


def analizar_diferencias_clientes(mayor: pd.DataFrame, banco: pd.DataFrame) -> dict:
    """Montos en centavos para evitar redondeos; el resultado monetario se presenta en pesos.

    El universo de comparación se limita a ingresos en banco y partidas Debe del mayor.
    Solo se asignan a cliente importes con código SIGMA inequívocamente identificado.
    No incorpora cargos y retenciones bancarias, ni cruza pagos a proveedores.
    """
    if not {"sigma_estado_banco", "sigma_codigo_banco"}.issubset(banco.columns) or not {
        "sigma_estado_mayor", "sigma_codigo_mayor"
    }.issubset(mayor.columns):
        return _vaciar()

    agrupado = defaultdict(lambda: [0, 0, 0, 0])
    diario = defaultdict(lambda: [0, 0, 0, 0])
    nombres: dict[str, str] = {}
    sin_identificar = []
    total_sin_banco = total_sin_mayor = 0

    for _, b in banco.iterrows():
        importe = int(b["monto"])
        if importe <= 0 or categoria_gasto(str(b.get("descripcion_banco", ""))):
            continue
        codigo = str(b.get("sigma_codigo_banco", "") or "")
        estado = str(b.get("sigma_estado_banco", ""))
        if estado == "Identificado" and codigo:
            agrupado[codigo][0] += importe
            agrupado[codigo][2] += 1
            diario[(b["fecha_op"], codigo)][0] += importe
            diario[(b["fecha_op"], codigo)][2] += 1
            nombres[codigo] = str(b.get("sigma_nombre_banco", "") or nombres.get(codigo, ""))
        else:
            total_sin_banco += importe
            sin_identificar.append({"Origen": "Banco", "Fecha": b["fecha_op"], "ID": b["id"],
                                    "Fila Excel": b["fila_excel"], "Importe $": importe / 100,
                                    "Motivo": estado or "Sin identificación SIGMA",
                                    "Descripción": str(b.get("nombre_banco", "") or b.get("descripcion_banco", ""))})

    for _, m in mayor.iterrows():
        importe = int(m["monto"])
        if importe <= 0:
            continue
        codigo = str(m.get("sigma_codigo_mayor", "") or "")
        estado = str(m.get("sigma_estado_mayor", ""))
        if estado == "Identificado" and codigo:
            agrupado[codigo][1] += importe
            agrupado[codigo][3] += 1
            diario[(m["fecha_op"], codigo)][1] += importe
            diario[(m["fecha_op"], codigo)][3] += 1
            nombres[codigo] = str(m.get("sigma_nombre_mayor", "") or nombres.get(codigo, ""))
        else:
            total_sin_mayor += importe
            sin_identificar.append({"Origen": "Mayor", "Fecha": m["fecha_op"], "ID": m["id"],
                                    "Fila Excel": m["fila_excel"], "Importe $": importe / 100,
                                    "Motivo": estado or "Sin identificación SIGMA",
                                    "Descripción": str(m.get("cuenta_nombre", "") or m.get("observacion", ""))})

    def construir(codigo: str, valores: list[int]) -> dict:
        b, m, nb, nm = valores
        delta = b - m
        if not delta:
            estado = "Importes iguales"
        elif b == 0:
            estado = "Solo en mayor"
        elif m == 0:
            estado = "Solo en banco"
        elif delta > 0:
            estado = "Banco supera mayor"
        else:
            estado = "Mayor supera banco"
        return {"Código SIGMA": codigo, "Cliente": nombres.get(codigo, ""),
                "Banco $": b / 100, "Mayor $": m / 100, "Diferencia $": delta / 100,
                "Mov. banco": nb, "Mov. mayor": nm, "Resultado": estado}

    filas_clientes = [construir(c, v) for c, v in agrupado.items()]
    filas_dias = [{"Fecha": fecha, **construir(c, v)} for (fecha, c), v in diario.items()]
    clientes = pd.DataFrame(filas_clientes, columns=COLUMNAS_CLIENTE)
    dias = pd.DataFrame(filas_dias, columns=COLUMNAS_DIA)
    if not clientes.empty:
        clientes = clientes.assign(_magnitud=clientes["Diferencia $"].abs()).sort_values(
            ["_magnitud", "Código SIGMA"], ascending=[False, True]
        ).drop(columns="_magnitud").reset_index(drop=True)
    if not dias.empty:
        dias = dias.assign(_magnitud=dias["Diferencia $"].abs()).sort_values(
            ["Fecha", "_magnitud"], ascending=[True, False]
        ).drop(columns="_magnitud").reset_index(drop=True)
    total_b = sum(v[0] for v in agrupado.values())
    total_m = sum(v[1] for v in agrupado.values())
    return {
        "disponible": True,
        "por_cliente": clientes, "por_dia": dias,
        "sin_identificar": pd.DataFrame(sin_identificar),
        "total_banco": total_b, "total_mayor": total_m,
        "sin_identificar_banco": total_sin_banco,
        "sin_identificar_mayor": total_sin_mayor,
        "con_diferencias": int((clientes["Diferencia $"] != 0).sum()) if not clientes.empty else 0,
    }


def conflicto_identidad_en_lote(registro: pd.Series) -> bool:
    """Impide validar en lote pagador y cliente SIGMA inequívocos pero diferentes."""
    cb = str(registro.get("Código SIGMA banco", "") or "")
    cm = str(registro.get("Código SIGMA mayor", "") or "")
    return bool(cb and cm and cb != cm)
