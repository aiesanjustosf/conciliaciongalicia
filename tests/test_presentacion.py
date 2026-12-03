"""Prevención de columnas con tipos mixtos en la interfaz Streamlit."""
import pandas as pd
from presentacion import preparar_tabla_visual


def test_asientos_mixtos_se_normalizan_solo_en_vista():
    origen = pd.DataFrame({
        "Asiento": [1234, "ASIENTO B", None],
        "Observación": ["Pago", 215, None],
        "Importe $": [10470739.04, 215.50, 0.0],
        "Fecha": pd.to_datetime(["2026-10-01", "2026-10-02", "2026-10-03"]),
    })
    salida = preparar_tabla_visual(origen)
    assert str(salida["Asiento"].dtype).startswith("string")
    assert salida["Asiento"].tolist()[:2] == ["1234", "ASIENTO B"]
    assert pd.isna(salida["Asiento"].iloc[-1])
    assert salida["Observación"].iloc[1] == "215"
    assert salida["Importe $"].tolist() == [10470739.04, 215.5, 0.0]
    assert pd.api.types.is_datetime64_any_dtype(salida["Fecha"])
    assert origen["Asiento"].iloc[0] == 1234


def test_tabla_vacia_o_textual():
    df = pd.DataFrame({"Cliente": ["A", "B"], "Codigo": ["001", "002"]})
    out = preparar_tabla_visual(df)
    assert list(out["Codigo"]) == ["001", "002"]
    assert preparar_tabla_visual(df.iloc[:0]).empty
