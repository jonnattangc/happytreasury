import os
import sys
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from services import audit_service  # noqa: E402
from services.audit_service import AuditoriaService  # noqa: E402


class _CursorFalso:
    """Cursor pymysql simulado: guarda las consultas y entrega resultados fijos."""

    def __init__(self, total=0, filas=None):
        self.total, self.filas, self.consultas = total, filas or [], []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=None):
        self.consultas.append((sql, params))

    def fetchone(self):
        return {'total': self.total}

    def fetchall(self):
        return self.filas


def _conexion(cursor):
    db = mock.MagicMock()
    db.cursor.return_value = cursor
    contexto = mock.MagicMock()
    contexto.__enter__.return_value = db
    return mock.patch.object(audit_service, 'get_db_connection', return_value=contexto)


def _request(endpoint, metodo='GET', view_args=None, args=None, json=None):
    request = mock.Mock()
    request.endpoint, request.method = endpoint, metodo
    request.view_args = view_args or {}
    request.args = args or {}
    request.get_json.return_value = json
    request.files = {}
    request.headers = {'User-Agent': 'test', 'X-Forwarded-For': '1.2.3.4, 10.0.0.1'}
    request.remote_addr = '127.0.0.1'
    request.cookies = {}
    return request


class TestAuditor(unittest.TestCase):

    def test_solo_rut_auditor(self):
        self.assertTrue(AuditoriaService.es_auditor({'rut': '15.173.808-7'}))
        self.assertFalse(AuditoriaService.es_auditor({'rut': '15.173.188-0'}))
        self.assertFalse(AuditoriaService.es_auditor(None))

    def test_tamano_pagina(self):
        for valor, esperado in ((10, 10), ('20', 20), (50, 50), (100, 100), (30, 10), (None, 10), ('x', 10)):
            self.assertEqual(AuditoriaService.normalizar_tamano(valor), esperado)


class TestRegistro(unittest.TestCase):

    def test_navegacion(self):
        cursor = _CursorFalso()
        request = _request('main.get_content', view_args={'page_name': 'transactions'}, args={'page': '2'})
        with _conexion(cursor):
            AuditoriaService.registrar_desde_respuesta(request, mock.Mock(status_code=200))
        params = cursor.consultas[0][1]
        self.assertEqual(params[0], 'navigation')
        self.assertEqual(params[3], 'Movimientos')
        self.assertIn('"page": "2"', params[4])
        self.assertEqual(params[6], '1.2.3.4')

    def test_accion_chat_guarda_pregunta(self):
        cursor = _CursorFalso()
        request = _request('main.chat', 'POST', json={'question': '¿cuánto debo?'})
        with _conexion(cursor):
            AuditoriaService.registrar_desde_respuesta(request, mock.Mock(status_code=200))
        params = cursor.consultas[0][1]
        self.assertEqual((params[0], params[3]), ('action', 'Pregunta al chat'))
        self.assertIn('¿cuánto debo?', params[4])

    def test_lecturas_de_fondo_no_se_registran(self):
        cursor = _CursorFalso()
        with _conexion(cursor):
            AuditoriaService.registrar_desde_respuesta(_request('main.get_notices'), mock.Mock(status_code=200))
        self.assertEqual(cursor.consultas, [])

    def test_error_bd_no_interrumpe(self):
        with mock.patch.object(audit_service, 'get_db_connection', side_effect=RuntimeError('bd caída')):
            AuditoriaService.registrar(_request('x'), 'login', 'Ingreso')


class TestEventosCliente(unittest.TestCase):

    def test_ver_movimiento_filtra_campos(self):
        cursor = _CursorFalso()
        detalle = {'tipo': 'recibida', 'monto': 15000, 'md5sum': 'abc', 'intruso': 'x', 'nombre': ''}
        with _conexion(cursor):
            ok = AuditoriaService.registrar_evento_cliente(_request('main.registrar_evento_auditoria', 'POST'),
                                                           'ver_movimiento', detalle)
        self.assertTrue(ok)
        params = cursor.consultas[0][1]
        self.assertEqual((params[0], params[3]), ('action', 'Ver detalle de movimiento'))
        self.assertIn('"monto": "15000"', params[4])
        self.assertNotIn('intruso', params[4])
        self.assertNotIn('nombre', params[4])

    def test_evento_desconocido_no_se_registra(self):
        cursor = _CursorFalso()
        with _conexion(cursor):
            self.assertFalse(AuditoriaService.registrar_evento_cliente(_request('x'), 'borrar_todo', {}))
            self.assertFalse(AuditoriaService.registrar_evento_cliente(_request('x'), None, None))
        self.assertEqual(cursor.consultas, [])

    def test_valores_largos_se_truncan(self):
        cursor = _CursorFalso()
        with _conexion(cursor):
            AuditoriaService.registrar_evento_cliente(_request('x'), 'ver_movimiento', {'nombre': 'a' * 1000})
        self.assertIn('a' * 255 + '"', cursor.consultas[0][1][4])
        self.assertNotIn('a' * 256, cursor.consultas[0][1][4])


class TestListar(unittest.TestCase):

    def test_paginacion_y_orden(self):
        filas = [{'id': 1, 'created_at': datetime(2026, 12, 1), 'event_type': 'login',
                  'detail': '{"mensaje": "ok"}'}]
        cursor = _CursorFalso(total=25, filas=filas)
        with _conexion(cursor):
            datos = AuditoriaService().listar(pagina=3, por_pagina=10)
        self.assertEqual((datos['pagina'], datos['total_paginas'], datos['por_pagina']), (3, 3, 10))
        sql, params = cursor.consultas[1]
        self.assertIn('ORDER BY created_at DESC', sql)
        self.assertEqual(params, (10, 20))
        self.assertEqual(datos['registros'][0]['tipo_texto'], 'Ingreso')
        self.assertEqual(datos['registros'][0]['detalle_texto'], 'mensaje: ok')

    def test_pagina_fuera_de_rango_y_tamano_invalido(self):
        cursor = _CursorFalso(total=5)
        with _conexion(cursor):
            datos = AuditoriaService().listar(pagina=9, por_pagina=33)
        self.assertEqual((datos['pagina'], datos['por_pagina']), (1, 10))


if __name__ == '__main__':
    unittest.main()
