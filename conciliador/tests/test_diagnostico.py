import unittest
from datetime import datetime, timedelta

from conciliacion import diagnosticar
from parsers import reparar_entidades
from parsers.modelo import Movimiento, ABONO

DIA = datetime(2026, 3, 25)


def mov(monto=150000, contraparte='Ana Perez Soto'):
    return Movimiento(linea=1, fecha=DIA, tiene_hora=False, monto=monto, tipo=ABONO, rut=None,
                      descripcion=f'Transferencia de {contraparte}', contraparte=contraparte)


def trx(md5, fecha, monto=150000, nombre='ANA PEREZ SOTO', trx_type='rx', estado='unreconciled'):
    return {'md5sum': md5, 'date_trx': fecha, 'amount': monto, 'name_origen': nombre,
            'trx_type': trx_type, 'reconciliation_status': estado}


def diag(movimiento, trxs, usados=frozenset()):
    return diagnosticar(movimiento, trxs, set(usados), 1, 0.9, ('tenpo',))


class TestDiagnosticar(unittest.TestCase):

    def test_sin_trx_del_mismo_monto(self):
        lineas = diag(mov(), [trx('a', DIA, monto=150001)])
        self.assertEqual(lineas, ['ninguna Trx de $150.000 entre 2026-03-22 y 2026-03-28'])

    def test_trx_del_dia_anterior_fuera_de_ventana(self):
        lineas = diag(mov(), [trx('a', DIA - timedelta(hours=2))])
        self.assertIn('fecha fuera de ventana', lineas[0])
        self.assertIn('-1 día(s)', lineas[0])

    def test_nombre_distinto_direccion_y_ya_conciliada(self):
        lineas = diag(mov(), [trx('a', DIA, nombre='PEDRO ROJAS', trx_type='enviada', estado='reconciled')])
        self.assertIn('ya estaba conciliada', lineas[0])
        self.assertIn('dirección distinta', lineas[0])
        self.assertIn("('anaperezsoto' vs 'pedrorojas')", lineas[0])
        self.assertIn('nombre distinto: similitud', lineas[0])

    def test_tomada_por_otro_movimiento(self):
        lineas = diag(mov(), [trx('a', DIA)], usados={'a'})
        self.assertIn('la tomó otro movimiento', lineas[0])


class TestEntidadesHtml(unittest.TestCase):

    def test_repara_entidades_con_y_sin_delimitadores(self):
        self.assertEqual(reparar_entidades('Mar?iacute?a Gabriela'), 'María Gabriela')
        self.assertEqual(reparar_entidades('Mar&iacute;a Mu&ntilde;oz'), 'María Muñoz')

    def test_no_toca_texto_que_no_es_entidad(self):
        self.assertEqual(reparar_entidades('¿Pago?abc? $ 30.000'), '¿Pago?abc? $ 30.000')


if __name__ == '__main__':
    unittest.main()
