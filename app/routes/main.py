import logging
import os
from urllib.parse import quote
from flask import Blueprint, render_template, make_response, request, jsonify, redirect

from flask_wtf.csrf import CSRFError

from extensions import csrf
from services.authorizator import Authorizator
from services.checker import Checker
from services.transaction_service import TransactionService
from services.page_service import PageService
from services.llm_service import LLMService
from services.configuration_service import ConfigurationService
from services.notice_service import NoticeService
from services.account_service import AccountService
from services.apoderado_service import ApoderadoService
from services.audit_service import AuditoriaService, TAMANO_PAGINA_DEFECTO
from services.conciliation_service import (
    ConciliacionService, ConciliacionDuplicada, ConciliacionNoConfigurada,
)


logger = logging.getLogger('HTTP')

main_bp = Blueprint('main', __name__)

SESSION_EXPIRED_SEC : int = int(os.environ.get('SESSION_EXPIRED_SEC', 0))
DELTA_SEC : int = int(os.environ.get('DELTA_SEC', 10))


def _tenant_uuid(data_auth: dict):
    return ConfigurationService.tenant_uid_from_auth(data_auth)


@main_bp.post('/intranet')
@csrf.exempt
def intranet_page():
    authorizator = Authorizator()
    data_json, http_code = authorizator.validate(request)
    if http_code == 200 and data_json.get('refresh') is True:
        apoderado = ApoderadoService.desde_request(request)
        if not apoderado:
            return jsonify({'error': 'Sesión de apoderado inválida'}), 401
        name = apoderado.get('nombre', '')
        role = str(data_json.get('user', {}).get('role', '')).lower()
        client_data = data_json.get('client', {})
        company = str(client_data.get('name_company', client_data.get('razon_social', '')))
        machine, machine_cookie_created = ConfigurationService.machine_from_request(request)

        response = make_response(render_template(
            'home.html', name=name, role=role, company=company, apoderado=apoderado,
            es_auditor=AuditoriaService.es_auditor(apoderado),
            account=AccountService().get_from_auth(data_json),
        ))
        ApoderadoService.set_cookie(response, apoderado, SESSION_EXPIRED_SEC + DELTA_SEC)
        response.set_cookie('access_token', data_json['access_token'],
                            path='/', max_age=SESSION_EXPIRED_SEC,
                            secure=True, httponly=True, samesite='Lax')
        response.set_cookie('refresh_token', data_json['refresh_token'],
                            path='/', max_age=SESSION_EXPIRED_SEC + DELTA_SEC,
                            secure=True, httponly=True, samesite='Lax')
        if machine_cookie_created:
            ConfigurationService.set_machine_cookie(response, machine)
        return response

    return jsonify(data_json), http_code

@main_bp.get('/get_content/<page_name>')
def get_content(page_name):
    authorizator = Authorizator()
    data_auth, http_code = authorizator.validate(request)
    if http_code == 200:
        apoderado = ApoderadoService.desde_request(request)
        # La auditoría solo la ven los RUT de AUDITORIA_RUTS.
        if page_name == 'auditoria' and not AuditoriaService.es_auditor(apoderado):
            return jsonify({'error': 'Acceso denegado'}), 403
        page_service = PageService()
        pagina = request.args.get('page', 1, type=int)
        search = request.args.get('search', '').strip() or None
        tipo = request.args.get('tipo', '').strip() or None
        per_page_defecto = TAMANO_PAGINA_DEFECTO if page_name == 'auditoria' else 20
        per_page = request.args.get('per_page', per_page_defecto, type=int)
        machine, machine_cookie_created = ConfigurationService.machine_from_request(request)
        response = make_response(
            page_service.get_page(
                page_name, data_auth, page=pagina, machine=machine,
                search=search, tipo=tipo, per_page=per_page,
                apoderado=apoderado,
            )
        )
        # Si el token fue refrescado, actualiza las cookies.
        if data_auth.get('refresh') is True:
            response.set_cookie('access_token', data_auth['access_token'],
                                path='/', max_age=SESSION_EXPIRED_SEC,
                                secure=True, httponly=True, samesite='Lax')
            response.set_cookie('refresh_token', data_auth['refresh_token'],
                                path='/', max_age=SESSION_EXPIRED_SEC + DELTA_SEC,
                                secure=True, httponly=True, samesite='Lax')
        if machine_cookie_created:
            ConfigurationService.set_machine_cookie(response, machine)
        return response, 200
    elif http_code == 401:
        return jsonify({'error': 'No autorizado'}), 401
    else:
        return "Contenido no encontrado", 404


@main_bp.get('/configuration')
def get_configuration():
    authorizator = Authorizator()
    data_auth, http_code = authorizator.validate(request)
    if http_code != 200:
        return jsonify({'error': 'No autorizado'}), 401 if http_code == 401 else http_code

    tenant_uuid = _tenant_uuid(data_auth)
    if not tenant_uuid:
        return jsonify({'error': 'El tenant no tiene un tenant_uid válido'}), 422

    try:
        machine, machine_cookie_created = ConfigurationService.machine_from_request(request)
        configuration = ConfigurationService().get(tenant_uuid, machine)
        response = jsonify({'tenant_uid': tenant_uuid, 'configuration': configuration})
        if machine_cookie_created:
            ConfigurationService.set_machine_cookie(response, machine)
        return response
    except ValueError as error:
        return jsonify({'error': str(error)}), 422
    except Exception:
        logger.exception('No se pudo leer la configuración del tenant')
        return jsonify({'error': 'No se pudo leer la configuración'}), 500


@main_bp.put('/configuration')
@csrf.exempt
def save_configuration():
    authorizator = Authorizator()
    data_auth, http_code = authorizator.validate(request)
    if http_code != 200:
        return jsonify({'error': 'No autorizado'}), 401 if http_code == 401 else http_code

    # La configuración pertenece a la máquina y al tenant, no al usuario.
    tenant_uuid = _tenant_uuid(data_auth)
    if not tenant_uuid:
        return jsonify({'error': 'El tenant no tiene un tenant_uid válido'}), 422

    payload = request.get_json(silent=True) or {}
    configuration = payload.get('configuration')
    if not isinstance(configuration, dict):
        return jsonify({'error': 'El campo configuration debe ser un objeto JSON'}), 400

    try:
        machine, machine_cookie_created = ConfigurationService.machine_from_request(request)
        saved = ConfigurationService().save(tenant_uuid, configuration, machine)
        response = jsonify({'tenant_uid': tenant_uuid, 'configuration': saved})
        if machine_cookie_created:
            ConfigurationService.set_machine_cookie(response, machine)
        return response, 200
    except ValueError as error:
        return jsonify({'error': str(error)}), 422
    except Exception:
        logger.exception('No se pudo guardar la configuración del tenant')
        return jsonify({'error': 'No se pudo guardar la configuración'}), 500


@main_bp.get('/notices')
def get_notices():
    authorizator = Authorizator()
    data_auth, http_code = authorizator.validate(request)
    if http_code != 200:
        return jsonify({'error': 'No autorizado'}), 401 if http_code == 401 else http_code

    tenant_uuid = _tenant_uuid(data_auth)
    if not tenant_uuid:
        return jsonify({'error': 'El tenant no tiene un tenant_uid válido'}), 422

    try:
        machine, machine_cookie_created = ConfigurationService.machine_from_request(request)
        notices = NoticeService().list(tenant_uuid, machine)
        response = jsonify({
            'notices': notices,
            'unread_count': sum(1 for notice in notices if not notice['is_read']),
        })
        if machine_cookie_created:
            ConfigurationService.set_machine_cookie(response, machine)
        return response
    except ValueError as error:
        return jsonify({'error': str(error)}), 422
    except Exception:
        logger.exception('No se pudieron leer los avisos')
        return jsonify({'error': 'No se pudieron leer los avisos'}), 500


@main_bp.put('/notices/read-all')
@csrf.exempt
def mark_all_notices_as_read():
    authorizator = Authorizator()
    data_auth, http_code = authorizator.validate(request)
    if http_code != 200:
        return jsonify({'error': 'No autorizado'}), 401 if http_code == 401 else http_code

    tenant_uuid = _tenant_uuid(data_auth)
    if not tenant_uuid:
        return jsonify({'error': 'El tenant no tiene un tenant_uid válido'}), 422

    try:
        machine, machine_cookie_created = ConfigurationService.machine_from_request(request)
        marked_count = NoticeService().mark_all_as_read(tenant_uuid, machine)
        response = jsonify({'marked_count': marked_count, 'unread_count': 0})
        if machine_cookie_created:
            ConfigurationService.set_machine_cookie(response, machine)
        return response
    except ValueError as error:
        return jsonify({'error': str(error)}), 422
    except Exception:
        logger.exception('No se pudieron marcar los avisos como leídos')
        return jsonify({'error': 'No se pudieron marcar los avisos como leídos'}), 500


@main_bp.put('/notices/<int:notice_id>/read')
@csrf.exempt
def mark_notice_as_read(notice_id: int):
    authorizator = Authorizator()
    data_auth, http_code = authorizator.validate(request)
    if http_code != 200:
        return jsonify({'error': 'No autorizado'}), 401 if http_code == 401 else http_code

    tenant_uuid = _tenant_uuid(data_auth)
    if not tenant_uuid:
        return jsonify({'error': 'El tenant no tiene un tenant_uid válido'}), 422

    try:
        machine, machine_cookie_created = ConfigurationService.machine_from_request(request)
        notice_service = NoticeService()
        if not notice_service.mark_as_read(tenant_uuid, notice_id, machine):
            return jsonify({'error': 'Aviso no encontrado'}), 404
        response = jsonify({
            'notice_id': notice_id,
            'unread_count': notice_service.unread_count(tenant_uuid, machine),
        })
        if machine_cookie_created:
            ConfigurationService.set_machine_cookie(response, machine)
        return response
    except ValueError as error:
        return jsonify({'error': str(error)}), 422
    except Exception:
        logger.exception('No se pudo marcar el aviso como leído')
        return jsonify({'error': 'No se pudo marcar el aviso como leído'}), 500


@main_bp.get('/transactions/summary')
def get_transactions_summary():
    authorizator = Authorizator()
    data_auth, http_code = authorizator.validate(request)
    if http_code != 200:
        return jsonify({'error': 'No autorizado'}), 401 if http_code == 401 else http_code

    try:
        response = jsonify(TransactionService().get_resumen(data=data_auth))
    except Exception:
        logger.exception('No se pudo obtener el resumen de transacciones')
        return jsonify({'error': 'No se pudo obtener el resumen de transacciones'}), 500

    if data_auth.get('refresh') is True:
        response.set_cookie('access_token', data_auth['access_token'],
                            path='/', max_age=SESSION_EXPIRED_SEC,
                            secure=True, httponly=True, samesite='Lax')
        response.set_cookie('refresh_token', data_auth['refresh_token'],
                            path='/', max_age=SESSION_EXPIRED_SEC + DELTA_SEC,
                            secure=True, httponly=True, samesite='Lax')
    return response


@main_bp.post('/chat')
@csrf.exempt
def chat():
    authorizator = Authorizator()
    data_auth, http_code = authorizator.validate(request)
    if http_code != 200:
        return jsonify({'error': 'No autorizado'}), 401 if http_code == 401 else http_code

    data = request.get_json(silent=True) or {}
    question = str(data.get('question', '')).strip()
    history = data.get('history', [])
    if not question:
        return jsonify({'error': 'Escribe una pregunta'}), 400
    if len(question) > 2000:
        return jsonify({'error': 'La pregunta es demasiado larga'}), 400
    if not isinstance(history, list):
        history = []
    history = history[-10:]

    answer = LLMService().ask(
        question, data=data_auth, history=history,
        apoderado=ApoderadoService.desde_request(request),
    )
    response = jsonify({'answer': answer})
    if data_auth.get('refresh') is True:
        response.set_cookie('access_token', data_auth['access_token'],
                            path='/', max_age=SESSION_EXPIRED_SEC,
                            secure=True, httponly=True, samesite='Lax')
        response.set_cookie('refresh_token', data_auth['refresh_token'],
                            path='/', max_age=SESSION_EXPIRED_SEC + DELTA_SEC,
                            secure=True, httponly=True, samesite='Lax')
    return response

@main_bp.post('/auditoria/evento')
@csrf.exempt
def registrar_evento_auditoria():
    """Acciones que ocurren solo en el navegador (ej. abrir el detalle de un movimiento)."""
    authorizator = Authorizator()
    data_auth, http_code = authorizator.validate(request)
    if http_code != 200:
        return jsonify({'error': 'No autorizado'}), 401 if http_code == 401 else http_code

    data = request.get_json(silent=True) or {}
    if not AuditoriaService.registrar_evento_cliente(request, data.get('evento'), data.get('detalle')):
        return jsonify({'error': 'Evento no válido'}), 400
    return '', 204


@main_bp.post('/conciliaciones')
def solicitar_conciliacion():
    # Sin @csrf.exempt: el formulario envía csrf_token.
    authorizator = Authorizator()
    data_auth, http_code = authorizator.validate(request)
    if http_code != 200:
        return jsonify({'error': 'No autorizado', 'sesion': True}), 401 if http_code == 401 else http_code

    tenant_uuid = _tenant_uuid(data_auth)
    if not tenant_uuid:
        return jsonify({'error': 'El tenant no tiene un tenant_uid válido'}), 422

    if not ConciliacionService.validar_clave(request.form.get('clave_maestra', '')):
        logger.warning(f'Clave maestra inválida al subir cartola (tenant={tenant_uuid})')
        return jsonify({'error': 'Clave maestra incorrecta'}), 401

    archivo = request.files.get('archivo')
    if archivo is None or not archivo.filename:
        return jsonify({'error': 'Selecciona un archivo PDF'}), 400
    if not archivo.filename.lower().endswith('.pdf'):
        return jsonify({'error': 'El archivo debe ser PDF'}), 400
    contenido = archivo.read()
    if not contenido.startswith(b'%PDF-'):
        return jsonify({'error': 'El archivo no es un PDF válido'}), 400

    usuario = data_auth.get('user') or {}
    try:
        resultado = ConciliacionService().solicitar(
            tenant_uuid, archivo.filename, contenido,
            usuario=str(usuario.get('username') or usuario.get('full_name') or ''),
        )
    except ConciliacionDuplicada:
        logger.warning(f'Esta cartola ya fue enviada a conciliar')
        return jsonify({'error': 'Esta cartola ya fue enviada a conciliar'}), 409
    except ConciliacionNoConfigurada:
        logger.error('Conciliación sin configurar: faltan variables de S3 o Kafka')
        return jsonify({'error': 'La conciliación no está disponible'}), 503
    except ValueError as error:
        return jsonify({'error': str(error)}), 422
    except Exception:
        logger.exception('No se pudo registrar la solicitud de conciliación')
        return jsonify({'error': 'No se pudo registrar la solicitud'}), 500

    response = jsonify(resultado)
    if data_auth.get('refresh') is True:
        response.set_cookie('access_token', data_auth['access_token'],
                            path='/', max_age=SESSION_EXPIRED_SEC,
                            secure=True, httponly=True, samesite='Lax')
        response.set_cookie('refresh_token', data_auth['refresh_token'],
                            path='/', max_age=SESSION_EXPIRED_SEC + DELTA_SEC,
                            secure=True, httponly=True, samesite='Lax')
    return response, 202


@main_bp.get('/conciliaciones/<int:id_conciliacion>/archivo')
def descargar_cartola(id_conciliacion: int):
    authorizator = Authorizator()
    data_auth, http_code = authorizator.validate(request)
    if http_code != 200:
        return jsonify({'error': 'No autorizado'}), 401 if http_code == 401 else http_code
    tenant_uuid = _tenant_uuid(data_auth)
    if not tenant_uuid:
        return jsonify({'error': 'El tenant no tiene un tenant_uid válido'}), 422
    try:
        url = ConciliacionService().url_descarga(tenant_uuid, id_conciliacion)
    except Exception:
        logger.exception(f'No se pudo generar la descarga de la cartola {id_conciliacion}')
        return jsonify({'error': 'No se pudo descargar la cartola'}), 503
    if not url:
        return jsonify({'error': 'Cartola no encontrada'}), 404
    response = redirect(url, code=302)
    response.headers['Cache-Control'] = 'no-store'
    return response


@main_bp.get('/conciliaciones/<int:id_conciliacion>/ver')
def ver_cartola(id_conciliacion: int):
    """Entrega el PDF inline (mismo origen) para mostrarlo en el modal de Ajustes."""
    authorizator = Authorizator()
    data_auth, http_code = authorizator.validate(request)
    if http_code != 200:
        return jsonify({'error': 'No autorizado'}), 401 if http_code == 401 else http_code
    tenant_uuid = _tenant_uuid(data_auth)
    if not tenant_uuid:
        return jsonify({'error': 'El tenant no tiene un tenant_uid válido'}), 422
    try:
        cartola = ConciliacionService().obtener_pdf(tenant_uuid, id_conciliacion)
    except Exception:
        logger.exception(f'No se pudo leer la cartola {id_conciliacion}')
        return jsonify({'error': 'No se pudo abrir la cartola'}), 503
    if not cartola:
        return jsonify({'error': 'Cartola no encontrada'}), 404
    nombre, contenido = cartola
    response = make_response(contenido)
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f"inline; filename*=UTF-8''{quote(nombre)}"
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@main_bp.app_errorhandler(413)
def archivo_muy_grande(e):
    return jsonify({'error': 'El archivo supera el tamaño máximo permitido'}), 413


@main_bp.app_errorhandler(CSRFError)
def csrf_invalido(e):
    return jsonify({'error': 'Sesión del formulario expirada, recarga la página'}), 400


@main_bp.app_errorhandler(404)
def not_found(e):
    return render_template('error.html'), 404


@main_bp.app_errorhandler(500)
def server_error(e):
    return render_template('error.html'), 500
