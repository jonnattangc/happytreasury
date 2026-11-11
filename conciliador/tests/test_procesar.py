import json
import unittest
from contextlib import contextmanager
from datetime import datetime
from unittest import mock

import conciliacion
from parsers.modelo import Movimiento, CARGO, ABONO

DIA = datetime(2026, 9, 2)


class CursorFalso:
    def __init__(self, trxs):
        self.trxs = trxs
        self.sentencias = []
        self.rowcount = 0
        self._resultado = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=()):
        sql_plano = ' '.join(sql.split())
        self.sentencias.append((sql_plano, params))
        self.rowcount = 1
        if sql_plano.startswith('SELECT id, tenant_uid, status FROM reconciliations'):
            self._resultado = [{'id': 9, 'tenant_uid': 't1', 'status': 'processing'}]
        elif sql_plano.startswith('SELECT client_id FROM accounts'):
            self._resultado = [{'client_id': 2}]
        elif sql_plano.startswith('SELECT * FROM'):
            self._resultado = self.trxs
        else:
            self._resultado = []

    def fetchone(self):
        return self._resultado[0] if self._resultado else None

    def fetchall(self):
        return self._resultado


class TestProcesar(unittest.TestCase):

    def test_marca_trx_por_md5sum_y_deja_el_nombre_de_la_cartola(self):
        trxs = [
            {'id': 1, 'md5sum': 'm1', 'date_trx': DIA.replace(hour=11), 'amount': 94800, 'trx_type': 'enviada', 'name_origen': 'Tenpo'},
            {'id': 2, 'md5sum': 'm2', 'date_trx': DIA.replace(hour=9), 'amount': 60000, 'name_origen': 'ANA PEREZ SOTO'},
        ]
        movimientos = [
            Movimiento(1, DIA, False, 94800, CARGO, None, 'Transferencia a Libreria Central Spa', 'Libreria Central Spa'),
            Movimiento(2, DIA, False, 60000, ABONO, None, 'Transferencia de Ana Perez Soto', 'Ana Perez Soto'),
        ]
        cursor = CursorFalso(trxs)

        class ConexionFalsa:
            def cursor(self):
                return cursor

        @contextmanager
        def transaccion_falsa():
            yield ConexionFalsa()

        mensaje = {'reconciliation_id': 9, 'tenant_uid': 't1', 'bucket': 'b', 'key': 'k.pdf'}
        with mock.patch.object(conciliacion, 'transaccion', transaccion_falsa), \
                mock.patch.object(conciliacion, 'descargar_pdf', return_value=b'%PDF-'), \
                mock.patch.object(conciliacion, 'extraer_movimientos', return_value=movimientos):
            conciliacion.procesar(mensaje)

        sentencias = {sql.split(' WHERE')[0]: params for sql, params in cursor.sentencias}
        marcar = next(p for s, p in sentencias.items() if "SET reconciliation_status = 'reconciled'" in s)
        self.assertEqual(marcar[0], mensaje['reconciliation_id'])  # Trx.reconciliation_id
        self.assertEqual(marcar[1], '2')  # client_id
        self.assertEqual(sorted(marcar[2:]), ['m1', 'm2'])
        # Abono y cargo quedan con el nombre de la cartola.
        nombres = sorted(p for s, p in cursor.sentencias if 'SET name_origen' in s)
        self.assertEqual(nombres, [('Ana Perez Soto', '2', 'm2', 'Ana Perez Soto'),
                                   ('Libreria Central Spa', '2', 'm1', 'Libreria Central Spa')])
        resultado = json.loads(next(p for s, p in sentencias.items() if "SET status = 'reconciled'" in s)[0])
        self.assertEqual((resultado['conciliados'], resultado['nombres_completados']), (2, 2))


if __name__ == '__main__':
    unittest.main()
