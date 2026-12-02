import logging
import os
import requests as http_client
from flask import Blueprint, render_template, make_response, request, jsonify, current_app
from flask_wtf.csrf import CSRFError

from extensions import csrf
from services.authorizator import Authorizator
from services.configuration_service import ConfigurationService
from services.account_service import AccountService
from services.apoderado_service import ApoderadoService, normalizar_rut
from services.audit_service import AuditoriaService

logger = logging.getLogger('HTTP')

auth_bp = Blueprint('auth', __name__)

SESSION_EXPIRED_SEC : int = int(os.environ.get('SESSION_EXPIRED_SEC', 0))
DELTA_SEC : int = int(os.environ.get('DELTA_SEC', 10))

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
    ApoderadoService.borrar_cookie(response)
    return response


@auth_bp.get('/')
@csrf.exempt
def login_page():
    return _render_login()


@auth_bp.post('/')
def home():
    # 1. El apoderado se valida por RUT en gral-purpose.user (papá/mamá).
    rut = normalizar_rut(request.form.get('rut'))
    if not rut:
        AuditoriaService.registrar(request, 'login_failed', 'RUT inválido',
                                   rut=str(request.form.get('rut') or '')[:20] or None)
        return _render_login(error_msg='RUT inválido')
    try:
        apoderado = ApoderadoService().buscar(rut)
    except Exception as e:
        logger.error(f"ERROR buscando apoderado: {e}")
        AuditoriaService.registrar(request, 'login_failed', 'Error validando apoderado', rut=rut)
        return _render_login(error_msg='No fue posible validar al apoderado')
    if not apoderado:
        logger.warning(f"Login rechazado: RUT {rut} no es apoderado")
        AuditoriaService.registrar(request, 'login_failed', 'Apoderado no registrado', rut=rut)
        return _render_login(error_msg='Apoderado no registrado')

    # 2. La clave se valida en sec-api con el usuario compartido "tercero".
    usuario_tercero = os.getenv('AUTH_TERCERO_USER')
    if not usuario_tercero:
        logger.error("ERROR login — AUTH_TERCERO_USER ausente")
        AuditoriaService.registrar(request, 'login_failed', 'Error de configuración', apoderado=apoderado)
        return _render_login(error_msg='Error de configuración de autenticación')

    authorizator = Authorizator()
    data_json, http_code = authorizator.login(request, username=usuario_tercero)
    if http_code == 200:
        name: str = apoderado['nombre']
        role: str = str(data_json.get('user', {}).get('role', '')).lower()
        client_data = data_json.get('client', {})
        company: str = str(client_data.get('name_company', client_data.get('razon_social', '')))
        machine, machine_cookie_created = ConfigurationService.machine_from_request(request)
        response = make_response(render_template(
            'home.html', name=name, role=role, company=company, apoderado=apoderado,
            es_auditor=AuditoriaService.es_auditor(apoderado),
            account=AccountService().get_from_auth(data_json),
        ))
        ApoderadoService.set_cookie(response, apoderado, SESSION_EXPIRED_SEC + DELTA_SEC)
        AuditoriaService.registrar(request, 'login', 'Ingreso al sistema', apoderado=apoderado,
                                   http_status=200)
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
    AuditoriaService.registrar(request, 'login_failed', 'Clave rechazada', apoderado=apoderado,
                               detalle={'mensaje': message[:255]}, http_status=http_code)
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
    apoderado = ApoderadoService.desde_request(request)
    if apoderado:
        AuditoriaService.registrar(request, 'logout', 'Salida del sistema', apoderado=apoderado)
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
    ApoderadoService.borrar_cookie(response)
    return response, 400
