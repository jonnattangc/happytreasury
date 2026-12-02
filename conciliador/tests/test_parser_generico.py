import unittest
from datetime import datetime

from parsers.generico import extraer, normalizar_rut
from parsers.modelo import ABONO, CARGO, GANANCIA, TRANSFERENCIA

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
        self.todos = extraer(CARTOLA_COLUMNAS)
        self.movimientos = [m for m in self.todos if m.categoria != GANANCIA]

    def test_ganancia_diaria_separada_y_totales_ignorados(self):
        self.assertEqual([m.monto for m in self.movimientos], [30000, 94800, 25000])
        ganancias = [m for m in self.todos if m.categoria == GANANCIA]
        self.assertEqual([(m.monto, m.tipo, m.fecha) for m in ganancias], [(712, ABONO, datetime(2026, 9, 1))])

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


# Cartola de diciembre emitida en enero; "Ganancia" y "diaria" en columnas distintas (como en
# algunos PDF de Tenpo) y un movimiento de fin del mes anterior.
CARTOLA_DICIEMBRE = """
Emisión            07/01/2026                                   Desde       01/12/2025
Moneda  Pesos chilenos                                          Hasta       31/12/2025
Fecha      Descripción                                  Tipo                 Cargos        Abonos
30/11      Transferencia de Ana Perez Soto              Carga de saldo                     $ 5.000
01/12      Ganancia  diaria  al  01/12/2025             Carga de saldo                     $ 178
02/12      Transferencia a Pedro Rojas                  Inversión            $ 38.990
31/12      Ganancia diaria al 31/12/2025                Carga de saldo                     $ 142
"""


class TestParserPeriodoYGanancia(unittest.TestCase):

    def setUp(self):
        self.todos = extraer(CARTOLA_DICIEMBRE)

    def test_anio_del_periodo_y_no_de_la_emision(self):
        fechas = [m.fecha.date().isoformat() for m in self.todos]
        self.assertEqual(fechas, ['2025-11-30', '2025-12-01', '2025-12-02', '2025-12-31'])

    def test_ganancia_con_columnas_separadas(self):
        categorias = [(m.monto, m.categoria) for m in self.todos]
        self.assertEqual(categorias, [(5000, TRANSFERENCIA), (178, GANANCIA), (38990, TRANSFERENCIA), (142, GANANCIA)])


if __name__ == '__main__':
    unittest.main()
