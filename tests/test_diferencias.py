"""El tablero es independiente del motor de conciliación: no aprueba movimientos."""
import unittest
from datetime import date
import pandas as pd
from diferencias import analizar_diferencias_clientes, conflicto_identidad_en_lote


class DiferenciasTest(unittest.TestCase):
    def setup(self, bank_values, mayor_values):
        bank = pd.DataFrame([
            dict(id=f"B{i}", fila_excel=i, fecha_op=date(2026, 10, 1), monto=imp,
                 descripcion_banco="TRANSFERENCIA DE TERCEROS", nombre_banco="PAGADOR",
                 sigma_estado_banco="Identificado" if code else "Sin CUIT",
                 sigma_codigo_banco=code, sigma_nombre_banco="CLIENTE")
            for i, (imp, code) in enumerate(bank_values, 1)
        ])
        may = pd.DataFrame([
            dict(id=f"M{i}", fila_excel=i, fecha_op=date(2026, 10, 1), monto=imp,
                 cuenta_nombre="CLIENTE", observacion="COBRO", sigma_estado_mayor="Identificado" if code else "Sin código de cliente",
                 sigma_codigo_mayor=code, sigma_nombre_mayor="CLIENTE")
            for i, (imp, code) in enumerate(mayor_values, 1)
        ])
        return analizar_diferencias_clientes(may, bank)

    def test_suma_mensual_de_varios_movimientos(self):
        r=self.setup([(10000,"000123"),(5000,"000123")],[(15000,"000123")])
        self.assertEqual(r['con_diferencias'],0)
        self.assertEqual(r['total_banco'],15000)
        self.assertEqual(r['total_mayor'],15000)
        self.assertEqual(r['por_cliente'].iloc[0]['Resultado'],'Importes iguales')
        self.assertEqual(r['por_cliente'].iloc[0]['Mov. banco'],2)

    def test_detecta_diferencia_en_centavos(self):
        r=self.setup([(10001,"000123")],[(10000,"000123")])
        self.assertEqual(r['con_diferencias'],1)
        self.assertAlmostEqual(r['por_cliente'].iloc[0]['Diferencia $'],0.01)

    def test_no_identificados_aparte(self):
        r=self.setup([(10000,""),(4000,"000123")],[(5000,""),(4000,"000123")])
        self.assertEqual(r['sin_identificar_banco'],10000)
        self.assertEqual(r['sin_identificar_mayor'],5000)
        self.assertEqual(r['con_diferencias'],0)
        self.assertEqual(len(r['sin_identificar']),2)

    def test_rechazo_conflicto_sigma_en_lote(self):
        r=pd.Series({'Código SIGMA banco':'000001','Código SIGMA mayor':'000002'})
        self.assertTrue(conflicto_identidad_en_lote(r))
        r['Código SIGMA mayor']='000001'
        self.assertFalse(conflicto_identidad_en_lote(r))

    def test_no_sigma_no_finge_resultados(self):
        r=analizar_diferencias_clientes(pd.DataFrame({'monto':[100]}),pd.DataFrame({'monto':[100]}))
        self.assertFalse(r['disponible'])
        self.assertTrue(r['por_cliente'].empty)


if __name__=='__main__': unittest.main()
