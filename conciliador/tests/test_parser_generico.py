import unittest
from datetime import datetime

from parsers.generico import extraer, normalizar_rut
from parsers.modelo import ABONO, CARGO

CARTOLA = """
BANCO DE PRUEBA                         CARTOLA HISTÓRICA
Período: 01/10/2026 al 31/10/2026
Fecha      Descripción                                    Cargos     Abonos       Saldo
01/10      SALDO INICIAL                                                        100.000
02/10 10:15 TRANSFERENCIA DE 12.345.678-5 JUAN PEREZ                  25.000     125.000
03/10 18:40:12 TRANSF A 11.111.111-1 LIBRERIA           10.000                  115.000
04/10      DEPOSITO EN EFECTIVO                                       5.000      120.000
05/10 09:00 PAGO 22.222.222-0 SUPERMERCADO              -3.500
Total abonos 30.000
"""


# Formato tipo Tenpo: sin hora, sin RUT, columna Tipo, montos con "$" y sin saldo.
CARTOLA_COLUMNAS = """
Emisión            03/10/2026                                   Desde       01/09/2026
Fecha      Descripción                                  Tipo                 Cargos        Abonos
01/09      Ganancia diaria al 01/09/2026                Carga de saldo                     $ 712
01/09      Transferencia de Ana Perez Soto              Carga de saldo                     $ 30.000
02/09      Transferencia a Libreria Central Spa         Inversión            $ 94.800
29/09      Transferencia a Pedro Rojas                  Inversión            $ 25.000
              Total cargos                     Total abonos
                $ 119.800                        $ 30.712
"""


class TestParserColumnas(unittest.TestCase):

    def setUp(self):
        self.movimientos = extraer(CARTOLA_COLUMNAS)

    def test_ignora_ganancia_diaria_y_totales(self):
        self.assertEqual([m.monto for m in self.movimientos], [30000, 94800, 25000])

    def test_cargo_o_abono_segun_columna(self):
        self.assertEqual([m.tipo for m in self.movimientos], [ABONO, CARGO, CARGO])

    def test_fecha_sin_hora_con_anio_del_periodo(self):
        self.assertEqual(self.movimientos[0].fecha, datetime(2026, 9, 1))
        self.assertFalse(self.movimientos[0].tiene_hora)
        self.assertIsNone(self.movimientos[0].rut)

    def test_contraparte_y_descripcion_sin_columna_tipo(self):
        self.assertEqual([m.contraparte for m in self.movimientos],
                         ['Ana Perez Soto', 'Libreria Central Spa', 'Pedro Rojas'])
        self.assertEqual(self.movimientos[0].descripcion, 'Transferencia de Ana Perez Soto')


class TestParserGenerico(unittest.TestCase):

    def setUp(self):
        self.movimientos = extraer(CARTOLA)

    def test_extrae_solo_lineas_con_fecha_y_monto(self):
        # La fila de saldo inicial no es movimiento; las demás son 4.
        self.assertEqual([m.monto for m in self.movimientos], [25000, 10000, 5000, 3500])

    def test_fecha_hora_y_anio_del_periodo(self):
        primero = self.movimientos[0]
        self.assertEqual(primero.fecha, datetime(2026, 10, 2, 10, 15))
        self.assertTrue(primero.tiene_hora)
        self.assertEqual(self.movimientos[1].fecha, datetime(2026, 10, 3, 18, 40, 12))
        self.assertFalse(self.movimientos[2].tiene_hora)

    def test_tipo_por_variacion_de_saldo_y_signo(self):
        self.assertEqual([m.tipo for m in self.movimientos], [ABONO, CARGO, ABONO, CARGO])

    def test_rut_normalizado_y_fuera_de_la_descripcion(self):
        self.assertEqual(self.movimientos[0].rut, '123456785')
        self.assertNotIn('12.345.678', self.movimientos[0].descripcion)
        self.assertIsNone(self.movimientos[2].rut)

    def test_normalizar_rut_valida_digito_verificador(self):
        self.assertEqual(normalizar_rut('12.345.678-5'), '123456785')
        self.assertEqual(normalizar_rut('11111111-1'), '111111111')
        self.assertIsNone(normalizar_rut('12.345.678-9'))
        self.assertIsNone(normalizar_rut(None))


if __name__ == '__main__':
    unittest.main()
