import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from services.transaction_service import TransactionService  # noqa: E402


class TestSimularGanancia(unittest.TestCase):

    def test_tasa_sobre_el_saldo_del_dia_anterior(self):
        # 1.000.000 al 0,01 % diario: 100 el primer día; el segundo rinde sobre 1.000.100.
        total = TransactionService.simular_ganancia(1_000_000, 0.0001, {}, date(2026, 11, 1), date(2026, 11, 2))
        self.assertEqual(total, 100 + 100)

    def test_movimientos_rinden_desde_el_dia_siguiente(self):
        movimientos = {date(2026, 11, 1): 1_000_000}
        total = TransactionService.simular_ganancia(1_000_000, 0.0001, movimientos, date(2026, 11, 1), date(2026, 11, 2))
        self.assertEqual(total, 100 + 200)

    def test_sin_dias_o_saldo_negativo(self):
        self.assertEqual(TransactionService.simular_ganancia(1_000, 0.1, {}, date(2026, 11, 2), date(2026, 11, 1)), 0)
        self.assertEqual(TransactionService.simular_ganancia(-5_000, 0.1, {}, date(2026, 11, 1), date(2026, 11, 1)), 0)


if __name__ == '__main__':
    unittest.main()
