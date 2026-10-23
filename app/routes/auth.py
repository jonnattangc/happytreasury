import logging
import os
import requests as http_client
from flask import Blueprint, render_template, make_response, request, jsonify, current_app
from flask_wtf.csrf import CSRFError

from extensions import csrf
from services.authorizator import Authorizator
from services.configuration_service import ConfigurationService
from services.account_service import AccountService

logger = logging.getLogger('HTTP')

auth_bp = Blueprint('auth', __name__)

SESSION_EXPIRED_SEC : int = int(os.environ.get('SESSION_EXPIRED_SEC', 0))

def _render_login(error_msg=None, success_msg=None):
    """Renderiza login.html limpiando los tokens de sesión."""
    response = make_response(render_template(
        'login.html',
        site_key=current_app.config.get('CF_SITE_KEY'),
        error_msg=error_msg,
        success_msg=success_msg,
    ))
    response.set_cookie('access_token', '', path='/', max_age=0)
    response.set_cookie('refresh_token', '', path='/', max_age=0)
    return response


@auth_bp.get('/')
@csrf.exempt
def login_page():
    return _render_login()


@auth_bp.post('/')
def home():
    authorizator = Authorizator()
    data_json, http_code = authorizator.login(request)
    if http_code == 200:
        name: str = str(data_json.get('user', {}).get('full_name', ''))
        role: str = str(data_json.get('user', {}).get('role', '')).lower()
        client_data = data_json.get('client', {})
        company: str = str(client_data.get('name_company', client_data.get('razon_social', '')))
        machine, machine_cookie_created = ConfigurationService.machine_from_request(request)
        response = make_response(render_template(
            'home.html', name=name, role=role, company=company,
            account=AccountService().get_from_auth(data_json),
        ))
        # response.set_cookie('session', '', path='/', max_age=0)
        response.set_cookie('access_token', data_json['access_token'],
                            path='/', max_age=SESSION_EXPIRED_SEC,
                            secure=True, httponly=True, samesite='Lax')
        response.set_cookie('refresh_token', data_json['refresh_token'],
                            path='/', max_age=SESSION_EXPIRED_SEC,
                            secure=True, httponly=True, samesite='Lax')
        if machine_cookie_created:
            ConfigurationService.set_machine_cookie(response, machine)
        return response
    message: str = str(data_json.get('message', 'Error de autenticación'))
    return _render_login(error_msg=message)


@auth_bp.post('/login/captcha')
@csrf.exempt
def captcha():
    data = request.get_json(silent=True) or {}
    token = data.get('token')
    if not token:
        return jsonify({'status': 'error', 'message': 'Token faltante'}), 400

    remoteip = (
        request.headers.get('CF-Connecting-IP')
        or request.headers.get('X-Forwarded-For')
        or request.remote_addr
    )
    logger.info(f"captcha desde {remoteip}")

    try:
        resp = http_client.post(
            'https://challenges.cloudflare.com/turnstile/v0/siteverify',
            data={
                'secret': current_app.config.get('CF_SECRET'),
                'response': token,
                'remoteip': remoteip,
            },
            timeout=10,
        )
        resp.raise_for_status()
        validation = resp.json()
        if validation.get('success'):
            return jsonify({'status': 'success', 'message': 'Verificación exitosa'})
        logger.warning(f"Turnstile rechazado: {validation}")
        return jsonify({
            'status': 'error',
            'message': 'Verificación fallida',
            'errors': validation.get('error-codes', []),
        }), 400
    except http_client.RequestException as e:
        logger.error(f"Turnstile error: {e}")
        return jsonify({'status': 'error', 'message': 'Servicio no disponible'}), 503


@auth_bp.get('/logout')
@csrf.exempt
def logout_page():
    access_token = request.cookies.get('access_token')
    authorizator = Authorizator()
    data_json, http_code = authorizator.logout(access_token)
    message = 'Su sesión ha sido cerrada'
    if http_code == 200:
        message = str(data_json.get('message', message))
    else:
        logger.error(f"Error al cerrar sesión: {data_json}")
    return _render_login(success_msg=message)


@auth_bp.app_errorhandler(CSRFError)
def handle_csrf_error(e):
    logger.error(f"Handler: {e}")
    response = make_response(render_template(
        'login.html',
        site_key=current_app.config.get('CF_SITE_KEY'),
        error_msg='Su sesión ha expirado. Inicie sesión nuevamente.',
    ))
    response.set_cookie('access_token', '', path='/', max_age=0, secure=True, httponly=True)
    response.set_cookie('refresh_token', '', path='/', max_age=0, secure=True, httponly=True)
    return response, 400
