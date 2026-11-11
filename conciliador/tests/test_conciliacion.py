import unittest
from datetime import datetime, timedelta

from conciliacion import conciliar, similitud_nombre
from parsers.modelo import Movimiento, ABONO, CARGO

TOLERANCIA = timedelta(minutes=5)
BASE = datetime(2026, 10, 2, 10, 15)
DIA = datetime(2026, 9, 29)


def trx(md5, fecha, monto, nombre='ANA PEREZ SOTO', rut='12.345.678-5', **extra):
    return {'id': hash(md5) % 1000, 'md5sum': md5, 'date_trx': fecha, 'amount': monto,
            'name_origen': nombre, 'rut_origen': rut, **extra}


def enviada(md5, fecha, monto):
    return trx(md5, fecha, monto, nombre='Tenpo', rut=None, trx_type='enviada')


def mov(linea, fecha, monto, rut='123456785', tipo=ABONO, tiene_hora=True):
    return Movimiento(linea=linea, fecha=fecha, tiene_hora=tiene_hora, monto=monto,
                      tipo=tipo, rut=rut, descripcion='x')


def mov_tenpo(linea, monto, contraparte, tipo=ABONO, fecha=DIA):
    return Movimiento(linea=linea, fecha=fecha, tiene_hora=False, monto=monto, tipo=tipo,
                      rut=None, descripcion=f'Transferencia {contraparte}', contraparte=contraparte)


class TestConciliarConHoraYRut(unittest.TestCase):

    def test_concilia_monto_rut_y_hora_dentro_de_tolerancia(self):
        pares, pendientes = conciliar([mov(1, BASE, 25000)], [trx('a', BASE + timedelta(minutes=4), 25000)], TOLERANCIA)
        self.assertEqual([(p['md5sum'], p['criterio']) for p in pares], [('a', 'monto_rut_hora')])
        self.assertEqual(pendientes, [])

    def test_fuera_de_tolerancia_no_concilia(self):
        pares, pendientes = conciliar([mov(1, BASE, 25000)], [trx('a', BASE + timedelta(minutes=6), 25000)], TOLERANCIA)
        self.assertEqual(pares, [])
        self.assertEqual(pendientes[0]['motivo'], 'sin_coincidencia')

    def test_monto_rut_o_direccion_distintos_no_concilian(self):
        trxs = [trx('a', BASE, 25001), trx('b', BASE, 25000, rut='11.111.111-1'), enviada('c', BASE, 25000)]
        pares, _ = conciliar([mov(1, BASE, 25000)], trxs, TOLERANCIA)
        self.assertEqual(pares, [])

    def test_sin_hora_rut_ni_nombre_no_se_concilian(self):
        movimientos = [mov(1, BASE, 100, tiene_hora=False), mov(2, BASE, 100, rut=None)]
        pares, pendientes = conciliar(movimientos, [trx('a', BASE, 100)], TOLERANCIA)
        self.assertEqual(pares, [])
        self.assertEqual([p['motivo'] for p in pendientes], ['sin_hora', 'sin_rut'])

    def test_trx_sin_md5sum_se_ignora(self):
        sin_md5 = trx(None, BASE, 25000)
        pares, _ = conciliar([mov(1, BASE, 25000)], [sin_md5], TOLERANCIA)
        self.assertEqual(pares, [])


class TestSimilitudNombre(unittest.TestCase):

    def test_ignora_espacios_mayusculas_y_caracteres_raros(self):
        self.assertEqual(similitud_nombre('Enrique Andres Garay Cabezas', 'Enrique Andresgaraycabezas'), 1.0)
        self.assertEqual(similitud_nombre('Raul Jonnattan Antonio', 'RAUL JONNATTANANTONIO'), 1.0)
        self.assertEqual(similitud_nombre('Ana-Maria  Perez.', 'ana maria perez'), 1.0)

    def test_tilde_o_caracter_danado_se_borran_en_ambos_lados(self):
        self.assertEqual(similitud_nombre('María Gabriela', 'Mar\ufffdA Gabriela'), 1.0)
        self.assertEqual(similitud_nombre('Ana Muñoz', 'Ana Mu\ufffdoz'), 1.0)

    def test_similitud_levenshtein_si_no_es_exacto(self):
        # Falta una letra en 29: 1 - 1/29.
        self.assertAlmostEqual(similitud_nombre('Rosalia De Lourdes Herrera Garcia',
                                                'Rosalia Delourdeherreragarcia'), 1 - 1 / 29)
        self.assertAlmostEqual(similitud_nombre('Ana Perez Soto', 'Juana Perezsoto'), 1 - 2 / 14)

    def test_nombres_distintos_tienen_similitud_baja(self):
        self.assertLess(similitud_nombre('Ana Perez', 'Ana Perez Rojas'), 0.9)
        self.assertLess(similitud_nombre('Rosalia De Lourdes Herrera', 'Romina Andreacastillomaluenda'), 0.5)
        self.assertEqual(similitud_nombre('', ''), 0.0)
        self.assertEqual(similitud_nombre(None, 'Ana Perez'), 0.0)


class TestAbonosPorNombre(unittest.TestCase):

    def test_concilia_monto_fecha_y_name_origen(self):
        trxs = [trx('a', DIA.replace(hour=21, minute=30), 15000, 'Ana Mariaperez')]
        pares, pendientes = conciliar([mov_tenpo(1, 15000, 'Ana Maria Perez')], trxs, TOLERANCIA)
        self.assertEqual([(p['md5sum'], p['criterio']) for p in pares], [('a', 'monto_fecha_nombre')])
        self.assertEqual(pares[0]['completar_nombre'], 'Ana Maria Perez')  # nombre de la cartola
        self.assertEqual(pendientes, [])

    def test_trx_del_dia_siguiente_si_dia_anterior_no(self):
        trxs = [trx('a', DIA + timedelta(days=1, hours=1), 15000, 'Ana Maria Perez'),
                trx('b', DIA - timedelta(hours=1), 15000, 'Ana Maria Perez')]
        pares, _ = conciliar([mov_tenpo(1, 15000, 'Ana Maria Perez')], trxs, TOLERANCIA)
        self.assertEqual([p['md5sum'] for p in pares], ['a'])

    def test_mismo_monto_y_dia_se_distingue_por_nombre(self):
        movimientos = [mov_tenpo(1, 30000, 'Ana Perez Soto'), mov_tenpo(2, 30000, 'Luis Rojas Diaz')]
        trxs = [trx('luis', DIA.replace(hour=9), 30000, 'LUIS ROJAS DIAZ'),
                trx('ana', DIA.replace(hour=10), 30000, 'ANA PEREZ SOTO')]
        pares, _ = conciliar(movimientos, trxs, TOLERANCIA)
        self.assertEqual({(p['linea'], p['md5sum']) for p in pares}, {(1, 'ana'), (2, 'luis')})

    def test_nombre_parecido_concilia_como_aproximado(self):
        trxs = [trx('a', DIA, 30000, 'Rosalia Delourdeherreragarcia')]  # falta una "s"
        pares, _ = conciliar([mov_tenpo(1, 30000, 'Rosalia De Lourdes Herrera Garcia')], trxs, TOLERANCIA)
        self.assertEqual(pares[0]['criterio'], 'monto_fecha_nombre_aprox')
        self.assertEqual(pares[0]['similitud_nombre'], 0.97)

    def test_bajo_el_umbral_no_concilia(self):
        trxs = [trx('a', DIA, 30000, 'Juana Perezsoto')]  # 86 %
        pares, _ = conciliar([mov_tenpo(1, 30000, 'Ana Perez Soto')], trxs, TOLERANCIA)
        self.assertEqual(pares, [])
        pares, _ = conciliar([mov_tenpo(1, 30000, 'Ana Perez Soto')], trxs, TOLERANCIA, similitud_min=0.8)
        self.assertEqual(len(pares), 1)

    def test_nombre_exacto_tiene_prioridad_sobre_parecido(self):
        # Dos abonos iguales el mismo día; cada uno debe ir a su nombre exacto aunque el otro se parezca.
        movimientos = [mov_tenpo(1, 30000, 'Ana Perez Soto'), mov_tenpo(2, 30000, 'Ana Perez Sota')]
        trxs = [trx('sota', DIA.replace(hour=9), 30000, 'Ana Perezsota'),
                trx('soto', DIA.replace(hour=10), 30000, 'Ana Perezsoto')]
        pares, _ = conciliar(movimientos, trxs, TOLERANCIA)
        self.assertEqual({(p['linea'], p['md5sum'], p['criterio']) for p in pares},
                         {(1, 'soto', 'monto_fecha_nombre'), (2, 'sota', 'monto_fecha_nombre')})

    def test_abono_no_concilia_con_trx_tenpo(self):
        pares, _ = conciliar([mov_tenpo(1, 15000, 'Ana Perez Soto')], [enviada('a', DIA, 15000)], TOLERANCIA)
        self.assertEqual(pares, [])

    def test_nombre_distinto_no_concilia(self):
        trxs = [trx('a', DIA, 15000, 'Pedro Gonzalez Mena')]
        pares, pendientes = conciliar([mov_tenpo(1, 15000, 'Ana Maria Perez')], trxs, TOLERANCIA)
        self.assertEqual(pares, [])
        self.assertEqual(pendientes[0]['motivo'], 'sin_coincidencia')


class TestCargosTenpo(unittest.TestCase):
    """Enviadas (trx_type) con name_origen = 'Tenpo': el destinatario sale de la cartola."""

    def test_concilia_y_completa_nombre(self):
        movimiento = mov_tenpo(1, 94800, 'Libreria Central Spa', tipo=CARGO)
        pares, pendientes = conciliar([movimiento], [enviada('a', DIA.replace(hour=12), 94800)], TOLERANCIA)
        self.assertEqual(pares[0]['criterio'], 'monto_fecha')
        self.assertEqual(pares[0]['completar_nombre'], 'Libreria Central Spa')
        self.assertEqual(pendientes, [])

    def test_cargo_no_concilia_con_trx_de_nombre_real(self):
        movimiento = mov_tenpo(1, 94800, 'Ana Perez Soto', tipo=CARGO)
        pares, _ = conciliar([movimiento], [trx('a', DIA, 94800, 'ANA PEREZ SOTO')], TOLERANCIA)
        self.assertEqual(pares, [])

    def test_mismo_monto_y_dia_se_asigna_por_date_trx(self):
        # Las Trx se recorren por date_trx (más temprana primero), sin importar cómo se insertaron.
        movimientos = [mov_tenpo(1, 40000, 'Ana Perez', tipo=CARGO), mov_tenpo(2, 40000, 'Luis Rojas', tipo=CARGO)]
        trxs = [enviada('tarde', DIA.replace(hour=18, minute=5), 40000),
                enviada('temprano', DIA.replace(hour=9, minute=40), 40000)]
        pares, _ = conciliar(movimientos, trxs, TOLERANCIA)
        self.assertEqual([(p['md5sum'], p['completar_nombre']) for p in pares],
                         [('temprano', 'Ana Perez'), ('tarde', 'Luis Rojas')])

    def test_mismo_dia_tiene_prioridad_sobre_dia_siguiente(self):
        movimientos = [mov_tenpo(1, 25000, 'Pedro Rojas', tipo=CARGO),
                       mov_tenpo(2, 25000, 'Ana Perez', tipo=CARGO, fecha=DIA + timedelta(days=1))]
        trxs = [enviada('dia1', DIA.replace(hour=23, minute=50), 25000),
                enviada('dia2', (DIA + timedelta(days=1)).replace(hour=8), 25000)]
        pares, _ = conciliar(movimientos, trxs, TOLERANCIA)
        self.assertEqual({(p['linea'], p['md5sum']) for p in pares}, {(1, 'dia1'), (2, 'dia2')})

    def test_direccion_la_define_trx_type(self):
        cargo = mov_tenpo(1, 5000, 'Pedro Rojas', tipo=CARGO)
        recibida_tenpo = trx('a', DIA, 5000, 'Tenpo', trx_type='rx')
        pares, _ = conciliar([cargo], [recibida_tenpo], TOLERANCIA)
        self.assertEqual(pares, [])

    def test_otro_dia_no_concilia(self):
        movimiento = mov_tenpo(1, 25000, 'Pedro Rojas', tipo=CARGO)
        pares, _ = conciliar([movimiento], [enviada('a', DIA + timedelta(days=2), 25000)], TOLERANCIA)
        self.assertEqual(pares, [])


if __name__ == '__main__':
    unittest.main()
