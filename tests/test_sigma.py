"""Casos de identidad SIGMA y coincidencias conservadoras, sin datos de clientes reales."""
import unittest
from datetime import date
import pandas as pd

from clientes_sigma import (codigo_del_mayor, codigo_cliente, limpiar_cuit, cuit_valido,
                            enriquecer_movimientos, leer_relaciones_csv, resumen_sigma)
from conciliador import conciliar
from reportes import generar_excel
from io import BytesIO


def cliente(codigo, nombre, cuit):
    return {"codigo": codigo, "nombre": nombre, "cuit": cuit, "comercio": "KIOSCO",
            "fila_sigma": 3, "cuit_valido": cuit_valido(cuit), "estado": "CUIT válido único"}


def banco(id_, monto, cuit, nombre="PAGADOR", dia=date(2026,10,1)):
    return {"id": id_, "fila_excel": int(id_[1:]), "fecha_op": dia, "monto": monto,
            "descripcion_banco": "TRANSFERENCIA DE TERCEROS", "nombre_banco": nombre,
            "cuit": cuit, "categoria_procesador": ""}


def mayor(id_, monto, cuenta, nombre="DISTINTO", dia=date(2026,10,1)):
    return {"id": id_, "fila_excel": int(id_[1:]), "fecha_op": dia, "monto": monto,
            "cuenta_codigo": cuenta, "cuenta_nombre": nombre, "observacion": "TRANSFERENCIA",
            "concepto": "", "texto": "TRANSFERENCIA", "comprobante": "CBRQ", "Asiento": 111}


class SigmaTest(unittest.TestCase):
    def setUp(self):
        self.padron = pd.DataFrame([cliente("000131", "CLIENTE PRUEBA", "27172022079"),
                                    cliente("000340", "SEGUNDO CLIENTE", "20143365167")])

    def test_normalizacion(self):
        self.assertEqual(codigo_del_mayor("000131-CLIENTE PRUEBA"), "000131")
        self.assertEqual(codigo_del_mayor(" 131 - CLIENTE PRUEBA"), "000131")
        self.assertEqual(codigo_cliente("131.0"), "000131")
        self.assertTrue(cuit_valido("27-17202207-9"))
        self.assertFalse(cuit_valido("00-45829839-0"))
        self.assertFalse(cuit_valido("50000000009"))

    def test_cruce_por_identidad_no_por_nombre(self):
        mb, bb = enriquecer_movimientos(pd.DataFrame([mayor("M8", 10000, "000131", "NOMBRE DIFERENTE")]),
                                        pd.DataFrame([banco("B5", 10000, "27-17202207-9", "ORDENANTE TRUNCADO")]),
                                        self.padron)
        r = conciliar(mb, bb)
        self.assertEqual(len(r["conciliados"]), 1)
        self.assertEqual(r["conciliados"].iloc[0]["Código SIGMA mayor"], "000131")
        self.assertIn("CUIT bancario vinculado", r["conciliados"].iloc[0]["Motivo"])

    def test_conflicto_pagador_a_otro_cliente(self):
        mb, bb = enriquecer_movimientos(pd.DataFrame([mayor("M8", 10000, "000131")]),
                                        pd.DataFrame([banco("B5", 10000, "20143365167")]), self.padron)
        r = conciliar(mb, bb)
        self.assertEqual(len(r["conciliados"]), 0)
        self.assertEqual(len(r["posibles"]), 1)
        self.assertIn("Identidad diferente", r["posibles"].iloc[0]["Motivo"])

    def test_cuit_compartido_bloquea_automatico(self):
        padron = pd.concat([self.padron, pd.DataFrame([cliente("000999", "TERCERA CUENTA", "27172022079")])], ignore_index=True)
        mb, bb = enriquecer_movimientos(pd.DataFrame([mayor("M8", 10000, "000131")]),
                                        pd.DataFrame([banco("B5", 10000, "27172022079")]), padron)
        r = conciliar(mb, bb)
        self.assertEqual(len(r["conciliados"]), 0)
        self.assertEqual(r["banco"].iloc[0]["sigma_estado_banco"], "CUIT compartido por varias cuentas")
        self.assertEqual(resumen_sigma(padron)["cuit_compartidos"], 1)

    def test_fecha_importe_signo_y_duplicados_siguen_obligatorios(self):
        mb, bb = enriquecer_movimientos(pd.DataFrame([
            mayor("M8", 10000, "000131"), mayor("M9", 10000, "000131")]),
            pd.DataFrame([banco("B5", 10000, "27172022079")]), self.padron)
        r = conciliar(mb, bb)
        self.assertEqual(len(r["conciliados"]), 0)
        self.assertEqual(len(r["ambiguos"]), 2)

    def test_relacion_tercero_sigue_siendo_sugerencia(self):
        rel = [{"cuit_pagador": "20143365167", "codigo_cliente": "000131", "origen": "Prueba"}]
        mb, bb = enriquecer_movimientos(pd.DataFrame([mayor("M8", 10000, "000131")]),
                                        pd.DataFrame([banco("B5", 10000, "20143365167")]), self.padron, rel)
        r = conciliar(mb, bb)
        self.assertEqual(len(r["conciliados"]), 0)
        self.assertIn("relación confirmada", r["posibles"].iloc[0]["Motivo"])

    def test_relaciones_csv(self):
        data = b'cuit_pagador,codigo_cliente,origen\n20143365167,000131,manual\n20143365167,000131,manual\n'
        self.assertEqual(len(leer_relaciones_csv(data)), 1)


if __name__ == '__main__':
    unittest.main()
