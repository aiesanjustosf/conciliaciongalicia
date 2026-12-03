"""Regresiones del caso CCPC/CHESS y observación de cliente."""
from datetime import date
import unittest

import pandas as pd

from clientes_sigma import enriquecer_movimientos
from conciliador import conciliar
from diferencias import analizar_diferencias_clientes
from observaciones_cliente import construir_indice, identificar_observacion


def cliente(codigo, nombre, cuit):
    return dict(codigo=codigo, nombre=nombre, cuit=cuit, cuit_valido=bool(cuit),
                comercio="", fila_sigma=5, estado="CUIT válido único")


def mayor(monto, observacion, comp="CCPC", concept="asiento chess", cuenta="", id_="M184"):
    return dict(id=id_, fila_excel=int(id_[1:]), fecha_op=date(2026,10,5),
                monto=monto, cuenta_codigo=cuenta, cuenta_nombre="" if not cuenta else "CLIENTE DEFINIDO",
                observacion=observacion, concepto=concept, comprobante=comp, Asiento=123)


def banco(monto, codigo_cuit="27172022079", id_="B22"):
    return dict(id=id_, fila_excel=int(id_[1:]), fecha_op=date(2026,10,5), monto=monto,
                descripcion_banco="TRANSFERENCIA DE TERCEROS", nombre_banco="PIETRANI PABLO",
                cuit=codigo_cuit, categoria_procesador="")


class ObservacionesTest(unittest.TestCase):
    def setUp(self):
        self.padron = pd.DataFrame([
            cliente("000252", "PIETRANI PABLO DARIO", "27172022079"),
            cliente("000340", "SEGUNDO CLIENTE", "20143365167"),
        ])

    def test_cliente_en_observacion_exacta_se_asocia_para_totales(self):
        mayor_df, banco_df = enriquecer_movimientos(
            pd.DataFrame([mayor(150000, "transf pietrani 2-10")]),
            pd.DataFrame([banco(150000)]), self.padron)
        m = mayor_df.iloc[0]
        self.assertEqual(m.sigma_codigo_mayor, "000252")
        self.assertEqual(m.sigma_fuente_mayor, "Observación (apellido único)")
        diferencias = analizar_diferencias_clientes(mayor_df,banco_df)
        self.assertEqual(diferencias["con_diferencias"], 0)
        self.assertEqual(diferencias["total_mayor"], 150000)
        # Nunca dar por conciliado 1:1 solo porque el apellido aparece en observación.
        r = conciliar(mayor_df,banco_df)
        self.assertEqual(len(r["conciliados"]), 0)
        self.assertEqual(len(r["posibles"]), 1)
        self.assertIn("observación", r["posibles"].iloc[0]["Motivo"])

    def test_varios_asientos_chess_suman_por_cliente(self):
        movs = [mayor(100000,"transf pietrani 2-10", id_="M184"),
                mayor(200000,"transf pietrani 19-10", id_="M1203")]
        m,b = enriquecer_movimientos(pd.DataFrame(movs),pd.DataFrame([banco(300000)]),self.padron)
        r=analizar_diferencias_clientes(m,b)
        self.assertEqual(r["total_mayor"], 300000)
        self.assertEqual(r["por_cliente"].iloc[0]["Mov. mayor"],2)
        self.assertEqual(r["con_diferencias"],0)

    def test_error_ortografico_no_se_imputa_sin_confirmacion(self):
        mov = pd.DataFrame([mayor(100000,"transf pietroni 2-10")])
        b = pd.DataFrame([banco(100000)])
        m1,b1 = enriquecer_movimientos(mov,b,self.padron)
        self.assertEqual(m1.iloc[0].sigma_estado_mayor, "Observación para revisar")
        self.assertEqual(m1.iloc[0].sigma_codigo_sugerido_mayor, "000252")
        self.assertEqual(m1.iloc[0].sigma_codigo_mayor, "")
        self.assertEqual(analizar_diferencias_clientes(m1,b1)["total_mayor"],0)
        m2,b2 = enriquecer_movimientos(mov,b,self.padron,
                                       confirmaciones_observacion={"M184":"000252"})
        self.assertEqual(m2.iloc[0].sigma_codigo_mayor,"000252")
        self.assertEqual(m2.iloc[0].sigma_fuente_mayor,"Observación validada manualmente")
        self.assertEqual(analizar_diferencias_clientes(m2,b2)["total_mayor"],100000)
        self.assertEqual(len(conciliar(m2,b2)["conciliados"]),0)

    def test_no_se_asigna_un_apellido_compartido(self):
        varios = pd.concat([self.padron, pd.DataFrame([
            cliente("000253","PIETRANI OTRO TITULAR","20999111223")])], ignore_index=True)
        indice=construir_indice(varios)
        r=identificar_observacion(mayor(10000,"transf pietrani 2-10"), indice)
        self.assertEqual(r["estado"],"Observación ambigua")
        self.assertEqual(r["codigo"],"")

    def test_no_reconoce_movimientos_ajenos_a_chess(self):
        indice=construir_indice(self.padron)
        self.assertEqual(identificar_observacion(mayor(10000,"transf pietrani 2-10",comp="GAST",concept="gasto"),indice)["codigo"],"")
        self.assertEqual(identificar_observacion(mayor(10000,"cobro pietrani",comp="CCPC"),indice)["codigo"],"")

    def test_cuenta_asociada_conserva_prioridad(self):
        mov = mayor(100000,"transf pietrani 2-10", cuenta="000340")
        m,b = enriquecer_movimientos(pd.DataFrame([mov]),pd.DataFrame([banco(100000)]),self.padron)
        self.assertEqual(m.iloc[0].sigma_codigo_mayor,"000340")
        self.assertEqual(m.iloc[0].sigma_fuente_mayor,"Cuenta Asociada")
        self.assertEqual(len(conciliar(m,b)["conciliados"]),0)

    def test_confirmacion_no_acepta_codigo_ajeno_a_sugerencia(self):
        m,b=enriquecer_movimientos(pd.DataFrame([mayor(10000,"transf pietroni 2-10")]),
              pd.DataFrame([banco(10000)]),self.padron,confirmaciones_observacion={"M184":"000340"})
        self.assertEqual(m.iloc[0].sigma_codigo_mayor, "")


if __name__=="__main__": unittest.main()
