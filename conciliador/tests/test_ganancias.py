import json
import unittest
from datetime import datetime

import conciliacion
from parsers.modelo import Movimiento, ABONO, GANANCIA, TRANSFERENCIA


def ganancia(dia: str, monto: int) -> Movimiento:
    return Movimiento(0, datetime.fromisoformat(dia), False, monto, ABONO, None, 'Ganancia diaria',
                      categoria=GANANCIA)


class CursorGanancias:
    """Simula Trx: apertura del cliente y Trx de ganancia existentes por md5sum."""

    def __init__(self, apertura=None, existentes=None):
        self.apertura = apertura
        self.existentes = existentes or {}
        self.sentencias = []
        self._resultado = None

    def execute(self, sql, params=()):
        sql_plano = ' '.join(sql.split())
        self.sentencias.append((sql_plano, params))
        if sql_plano.startswith('SELECT MAX(date_trx)'):
            self._resultado = {'fecha': self.apertura}
        elif sql_plano.startswith('SELECT id, metadata FROM'):
            self._resultado = self.existentes.get(params[1])
        else:
            self._resultado = None

    def fetchone(self):
        return self._resultado


class TestAgruparGanancias(unittest.TestCase):

    def test_agrupa_por_mes_y_omite_hasta_la_apertura(self):
        datos = [ganancia('2025-12-31', 142), ganancia('2026-01-01', 142), ganancia('2026-01-02', 143),
                 ganancia('2026-02-01', 143)]
        grupos = conciliacion.agrupar_ganancias(datos, desde_exclusivo=datetime(2025, 12, 31).date())
        self.assertEqual(grupos, {'2026-01': {'2026-01-01': 142, '2026-01-02': 143},
                                  '2026-02': {'2026-02-01': 143}})

    def test_separar_ganancias(self):
        transferencia = Movimiento(1, datetime(2026, 1, 5), False, 1000, ABONO, None, 'x', categoria=TRANSFERENCIA)
        transferencias, ganancias = conciliacion.separar_ganancias([transferencia, ganancia('2026-01-05', 10)])
        self.assertEqual((len(transferencias), len(ganancias)), (1, 1))


class TestRegistrarGanancias(unittest.TestCase):

    def test_crea_una_trx_por_mes_conciliada(self):
        cursor = CursorGanancias(apertura=datetime(2025, 12, 31, 23, 59, 59))
        datos = [ganancia('2025-12-31', 142), ganancia('2026-10-01', 709), ganancia('2026-10-31', 903)]
        resumen = conciliacion.registrar_ganancias(cursor, '`gp`.`Trx`', 2, datos, 10)

        self.assertEqual(resumen, [{'periodo': '2026-10', 'dias': 2, 'monto': 1612,
                                    'md5sum': conciliacion.md5_ganancia(2, '2026-10'), 'accion': 'creada'}])
        sql, params = next((s, p) for s, p in cursor.sentencias if s.startswith('INSERT'))
        metadata, nombre, monto, _, fecha, md5sum, client_id, tipo, id_conciliacion = params
        self.assertEqual((nombre, monto, fecha, client_id, tipo, id_conciliacion),
                         ('Ganancia diaria', 1612, datetime(2026, 10, 31, 23, 59, 59), 2, 'ganancia', 10))
        self.assertIn("'reconciled'", sql)
        self.assertEqual(json.loads(metadata)['dias'], {'2026-10-01': 709, '2026-10-31': 903})

    def test_reprocesar_el_mismo_mes_no_duplica(self):
        md5sum = conciliacion.md5_ganancia(2, '2026-10')
        previo = {'id': 77, 'metadata': json.dumps({'dias': {'2026-10-01': 709, '2026-10-02': 713}})}
        cursor = CursorGanancias(existentes={md5sum: previo})
        # La nueva cartola repite el 02/10 y agrega el 03/10.
        resumen = conciliacion.registrar_ganancias(
            cursor, '`gp`.`Trx`', 2, [ganancia('2026-10-02', 713), ganancia('2026-10-03', 713)], 11)

        self.assertEqual((resumen[0]['monto'], resumen[0]['dias'], resumen[0]['accion']), (2135, 3, 'actualizada'))
        self.assertFalse(any(s.startswith('INSERT') for s, _ in cursor.sentencias))
        _, params = next((s, p) for s, p in cursor.sentencias if s.startswith('UPDATE'))
        self.assertEqual((params[0], params[1], params[4], params[5]),
                         (2135, datetime(2026, 10, 3, 23, 59, 59), 11, 77))

    def test_sin_apertura_registra_todo(self):
        cursor = CursorGanancias(apertura=None)
        resumen = conciliacion.registrar_ganancias(cursor, '`gp`.`Trx`', 2, [ganancia('2025-12-31', 142)], 1)
        self.assertEqual(resumen[0]['periodo'], '2025-12')


if __name__ == '__main__':
    unittest.main()
