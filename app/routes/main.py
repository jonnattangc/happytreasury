import logging
import os
from flask import Blueprint, render_template, make_response, request, jsonify

from extensions import csrf
from services.authorizator import Authorizator
from services.checker import Checker
from services.transaction_service import TransactionService
from services.page_service import PageService
from services.llm_service import LLMService
from services.configuration_service import ConfigurationService
from services.notice_service import NoticeService
from services.account_service import AccountService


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
        name = str(data_json.get('user', {}).get('full_name', ''))
        role = str(data_json.get('user', {}).get('role', '')).lower()
        client_data = data_json.get('client', {})
        company = str(client_data.get('name_company', client_data.get('razon_social', '')))
        machine, machine_cookie_created = ConfigurationService.machine_from_request(request)

        response = make_response(render_template(
            'home.html', name=name, role=role, company=company,
            account=AccountService().get_from_auth(data_json),
        ))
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
        page_service = PageService()
        pagina = request.args.get('page', 1, type=int)
        search = request.args.get('search', '').strip() or None
        tipo = request.args.get('tipo', '').strip() or None
        per_page = request.args.get('per_page', 20, type=int)
        machine, machine_cookie_created = ConfigurationService.machine_from_request(request)
        response = make_response(
            page_service.get_page(
                page_name, data_auth, page=pagina, machine=machine,
                search=search, tipo=tipo, per_page=per_page,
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

    answer = LLMService().ask(question, data=data_auth, history=history)
    response = jsonify({'answer': answer})
    if data_auth.get('refresh') is True:
        response.set_cookie('access_token', data_auth['access_token'],
                            path='/', max_age=SESSION_EXPIRED_SEC,
                            secure=True, httponly=True, samesite='Lax')
        response.set_cookie('refresh_token', data_auth['refresh_token'],
                            path='/', max_age=SESSION_EXPIRED_SEC + DELTA_SEC,
                            secure=True, httponly=True, samesite='Lax')
    return response

@main_bp.app_errorhandler(404)
def not_found(e):
    return render_template('error.html'), 404


@main_bp.app_errorhandler(500)
def server_error(e):
    return render_template('error.html'), 500
