import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from services.apoderado_service import ApoderadoService, normalizar_rut  # noqa: E402


class TestNormalizarRut(unittest.TestCase):

    def test_formatos_validos(self):
        for entrada in ('15.173.188-7', '15173188-7', '151731887', ' 15.173.188 - 7 '):
            self.assertEqual(normalizar_rut(entrada), '15.173.188-7')

    def test_k_minuscula_queda_mayuscula(self):
        self.assertEqual(normalizar_rut('10.000.013-k'), '10.000.013-K')

    def test_rut_7_digitos(self):
        self.assertEqual(normalizar_rut('1.000.005-K'), '1.000.005-K')

    def test_invalidos(self):
        for entrada in (None, '', 'abc', '123-4', '15.173.188-X'):
            self.assertIsNone(normalizar_rut(entrada))

    def test_dv_incorrecto_no_bloquea(self):
        self.assertEqual(normalizar_rut('15173188-0'), '15.173.188-0')
        self.assertEqual(normalizar_rut('15.173.188-7'), '15.173.188-7')


class TestArmarApoderado(unittest.TestCase):

    def test_sin_filas(self):
        self.assertIsNone(ApoderadoService.armar('15.173.188-7', []))

    def test_papa_con_dos_hijos(self):
        filas = [
            {'name': 'Juan', 'user_type': 3, 'hijo_id': 10, 'hijo_nombre': 'Ana', 'hijo_curso': '3A'},
            {'name': 'Juan', 'user_type': 3, 'hijo_id': 11, 'hijo_nombre': 'Luis', 'hijo_curso': '3A'},
            {'name': 'Juan', 'user_type': 3, 'hijo_id': 10, 'hijo_nombre': 'Ana', 'hijo_curso': '3A'},
        ]
        datos = ApoderadoService.armar('15.173.188-7', filas)
        self.assertEqual(datos['nombre'], 'Juan')
        self.assertEqual(datos['parentesco'], 'papá')
        self.assertEqual([a['id'] for a in datos['alumnos']], [10, 11])

    def test_mama_sin_hijo_vinculado(self):
        filas = [{'name': 'María', 'user_type': 2, 'hijo_id': None, 'hijo_nombre': None, 'hijo_curso': None}]
        datos = ApoderadoService.armar('15.173.188-7', filas)
        self.assertEqual(datos['parentesco'], 'mamá')
        self.assertEqual(datos['alumnos'], [])


class TestCookieApoderado(unittest.TestCase):

    @mock.patch.dict(os.environ, {'SECRET_KEY_CSRF': 'clave-test'})
    def test_ida_y_vuelta_y_firma_invalida(self):
        datos = {'rut': '15.173.188-7', 'nombre': 'Juan', 'parentesco': 'papá', 'alumnos': []}
        valor = ApoderadoService._serializador().dumps(datos)
        request = mock.Mock(cookies={'apoderado': valor})
        self.assertEqual(ApoderadoService.desde_request(request), datos)
        request = mock.Mock(cookies={'apoderado': valor + 'x'})
        self.assertIsNone(ApoderadoService.desde_request(request))


if __name__ == '__main__':
    unittest.main()
