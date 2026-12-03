"""Adaptadores para mostrar tablas de Excel en Streamlit sin errores de Arrow.

Los archivos de origen no se modifican: la normalización es SOLO para la vista.
"""
from __future__ import annotations

import pandas as pd


def preparar_tabla_visual(df: pd.DataFrame) -> pd.DataFrame:
    """Devuelve una copia apta para Streamlit/pyarrow.

    Excel suele mezclar números y textos en la misma columna (por ejemplo,
    'Asiento' = 123456 y 'Asiento' = 'S/N'). Arrow requiere un tipo homogéneo.
    Se unifican únicamente las columnas de dtype object como texto, dejando
    importes, fechas tipadas y demás columnas numéricas intactas.
    """
    if not isinstance(df, pd.DataFrame):
        raise TypeError("Se esperaba una tabla de pandas.")
    vista = df.copy()
    for col in vista.select_dtypes(include=["object"]).columns:
        def texto_seguro(valor: object) -> str | None:
            if valor is None:
                return None
            try:
                ausente = pd.isna(valor)
                if isinstance(ausente, (bool, int)) and ausente:
                    return None
            except (TypeError, ValueError):
                pass
            return str(valor)

        vista[col] = vista[col].map(texto_seguro).astype("string")
    return vista
