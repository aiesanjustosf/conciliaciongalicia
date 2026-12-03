"""Pruebas estructurales sin levantar el servidor Streamlit."""
import ast
from pathlib import Path
import unittest


APP = Path(__file__).parents[1] / "app.py"


class InterfazV24Tests(unittest.TestCase):
    def test_codigo_compila(self):
        ast.parse(APP.read_text(encoding="utf-8"))

    def test_cargas_en_pagina_principal(self):
        codigo = APP.read_text(encoding="utf-8")
        self.assertIn("st.columns(3, gap=\"medium\")", codigo)
        for etiqueta in ["1. Mayor contable", "2. Resumen Galicia procesado", "3. Clientes SIGMA"]:
            self.assertIn(etiqueta, codigo)
        self.assertNotIn("with st.sidebar:", codigo)

    def test_resumen_y_pase_explicado(self):
        codigo = APP.read_text(encoding="utf-8")
        self.assertIn('"Resumen inicial", "Diferencias por cliente"', codigo)
        self.assertIn("¿Qué significa 'pase de gastos'?", codigo)
        self.assertIn("Esto no significa que la diferencia sea un gasto sin contabilizar.", codigo)


if __name__ == "__main__":
    unittest.main()
