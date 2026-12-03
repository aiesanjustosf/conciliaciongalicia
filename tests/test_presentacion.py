"""Regresiones de las tablas de CHESS en Streamlit/PyArrow."""
from datetime import datetime
import pandas as pd
from presentacion import preparar_tabla_visual, preparar_tabla_texto_seguro


def _tabla_mixta():
    return pd.DataFrame({
        "Asiento": [1234, "ASIENTO B", None, pd.NA],
        "Observación": ["Pago", 215, None, "transf pietrani 19-10"],
        "Importe $": [10470739.04, 215.50, 0.0, -152.11],
        "Fecha": pd.to_datetime(["2026-10-01", "2026-10-02", "2026-10-03", "2026-10-19"]),
    })


def test_columnas_mixtas_normalizadas_sin_cambiar_montos():
    origen = _tabla_mixta()
    salida = preparar_tabla_visual(origen)
    assert salida["Asiento"].tolist()[:2] == ["1234", "ASIENTO B"]
    assert salida["Asiento"].tolist()[2:] == ["", ""]
    assert salida["Observación"].iloc[1] == "215"
    assert salida["Importe $"].tolist() == [10470739.04, 215.5, 0.0, -152.11]
    assert pd.api.types.is_datetime64_any_dtype(salida["Fecha"])
    assert origen["Asiento"].iloc[0] == 1234
    assert origen["Asiento"].iloc[2] is None


def test_vista_texto_segura_homogenea_y_argentina():
    origen = _tabla_mixta()
    salida = preparar_tabla_texto_seguro(origen)
    assert all(isinstance(value, str) for col in salida.columns for value in salida[col])
    assert salida["Asiento"].tolist() == ["1234", "ASIENTO B", "", ""]
    assert salida["Importe $"].tolist() == ["10.470.739,04", "215,50", "0,00", "-152,11"]
    assert salida["Fecha"].iloc[0] == "01/10/2026"
    assert origen["Importe $"].iloc[0] == 10470739.04


def test_booleano_de_editor_se_conserva_para_confirmar_lotes():
    tabla = pd.DataFrame({"Confirmar": [False, True], "Asiento": [1234, "ABC"], "ID banco": ["B1", "B2"]})
    salida = preparar_tabla_texto_seguro(tabla, mantener_booleanos=("Confirmar",))
    assert salida["Confirmar"].dtype == bool
    assert salida["Confirmar"].tolist() == [False, True]
    assert salida["Asiento"].tolist() == ["1234", "ABC"]
    assert salida["ID banco"].tolist() == ["B1", "B2"]


def test_nulos_listas_fechas_y_nombres_duplicados():
    origen = pd.DataFrame([[pd.NA, datetime(2026,10,1), [2, "X"]]], columns=["A", "Fecha", "A"])
    salida = preparar_tabla_texto_seguro(origen)
    assert salida.iloc[0].tolist() == ["", "01/10/2026", "[2, 'X']"]
    assert list(salida.columns) == ["A", "Fecha", "A"]


def test_tabla_vacia():
    df = pd.DataFrame(columns=["Cuenta", "Importe $"])
    assert preparar_tabla_visual(df).empty
    assert preparar_tabla_texto_seguro(df).empty
