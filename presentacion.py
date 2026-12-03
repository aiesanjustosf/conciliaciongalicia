"""Vistas seguras para Streamlit / PyArrow sin modificar datos contables.

Nunca se cambian los DataFrames empleados por el motor ni por el Excel.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from math import isfinite
import numbers

import pandas as pd


def _texto(valor: object, nombre: str = "", formato_monetario: bool = False) -> str:
    """Garantiza un único tipo Unicode por celda; evita excepciones de Arrow."""
    if valor is None or valor is pd.NA or valor is pd.NaT:
        return ""
    if isinstance(valor, (list, dict, tuple, set)):
        # También puede haber listas u otros tipos no escalares en fuentes futuras.
        return str(valor).replace("\x00", "")
    try:
        if bool(pd.isna(valor)):
            return ""
    except (TypeError, ValueError):
        pass
    if isinstance(valor, (date, datetime, pd.Timestamp)):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, (numbers.Real, Decimal)) and not isinstance(valor, bool):
        if not isfinite(float(valor)):
            return ""
        if formato_monetario and ("$" in str(nombre)):
            cadena = f"{float(valor):,.2f}"
            return cadena.replace(",", "@").replace(".", ",").replace("@", ".")
        if isinstance(valor, numbers.Integral) or float(valor).is_integer():
            return str(int(valor))
    return str(valor).replace("\x00", "")


def preparar_tabla_visual(df: pd.DataFrame) -> pd.DataFrame:
    """Vista principal: conserva datos numéricos/fechas y sanea columnas textuales.

    No se utiliza pandas.StringDtype porque puede generar incompatibilidades
    en ciertos pares de versiones pandas/pyarrow en Streamlit Cloud.
    """
    if not isinstance(df, pd.DataFrame):
        raise TypeError("Se esperaba una tabla de pandas")
    vista = df.copy(deep=True)
    for i in range(vista.shape[1]):
        serie = vista.iloc[:, i]
        if pd.api.types.is_object_dtype(serie.dtype) or pd.api.types.is_string_dtype(serie.dtype):
            # Explicitamente object con str/None en vez de extension StringDtype.
            valores = pd.Series([_texto(v) for v in serie], index=serie.index, dtype=object)
            vista.isetitem(i, valores)
    return vista


def preparar_tabla_texto_seguro(df: pd.DataFrame, mantener_booleanos: tuple[str, ...] = ()) -> pd.DataFrame:
    """Segunda vía *a prueba de columnas mixtas*: todo texto salvo checkboxes.

    Construye el DataFrame desde listas de cadenas Python, sin inferencia
    numérica ni extensiones pandas, para que Arrow reciba un tipo homogéneo.
    """
    if not isinstance(df, pd.DataFrame):
        raise TypeError("Se esperaba una tabla de pandas")
    if df.empty:
        return pd.DataFrame(columns=df.columns)
    columnas = []
    for i, nombre in enumerate(df.columns):
        serie = df.iloc[:, i]
        if str(nombre) in mantener_booleanos:
            valores = [bool(v) if not pd.isna(v) else False for v in serie]
        else:
            valores = [_texto(v, str(nombre), formato_monetario=True) for v in serie]
        columnas.append(valores)
    resultado = pd.DataFrame(index=range(len(df)))
    for i, (nombre, valores) in enumerate(zip(df.columns, columnas)):
        # isetitem permite nombres duplicados sin asignar dos veces la misma columna.
        resultado.insert(i, str(nombre), valores, allow_duplicates=True)
    return resultado
