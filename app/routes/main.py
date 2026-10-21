import logging
import os
from flask import Blueprint, render_template, make_response, request, jsonify

from extensions import csrf
from services.authorizator import Authorizator
from services.checker import Checker
from services.transaction_service import TransactionService
from services.page_service import PageService


logger = logging.getLogger('HTTP')

main_bp = Blueprint('main', __name__)

SESSION_EXPIRED_SEC : int = int(os.environ.get('SESSION_EXPIRED_SEC', 0))
DELTA_SEC : int = int(os.environ.get('DELTA_SEC', 10))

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

        response = make_response(render_template(
            'home.html', name=name, role=role, company=company
        ))
        response.set_cookie('access_token', data_json['access_token'],
                            path='/', max_age=SESSION_EXPIRED_SEC,
                            secure=True, httponly=True, samesite='Lax')
        response.set_cookie('refresh_token', data_json['refresh_token'],
                            path='/', max_age=SESSION_EXPIRED_SEC + DELTA_SEC,
                            secure=True, httponly=True, samesite='Lax')
        return response

    return jsonify(data_json), http_code

@main_bp.get('/get_content/<page_name>')
def get_content(page_name):
    authorizator = Authorizator()
    data_auth, http_code = authorizator.validate(request)
    if http_code == 200:
        page_service = PageService()
        pagina = request.args.get('page', 1, type=int)
        response = make_response(page_service.get_page(page_name, data_auth, page=pagina))
        # Si el token fue refrescado, actualiza las cookies.
        if data_auth.get('refresh') is True:
            response.set_cookie('access_token', data_auth['access_token'],
                                path='/', max_age=SESSION_EXPIRED_SEC,
                                secure=True, httponly=True, samesite='Lax')
            response.set_cookie('refresh_token', data_auth['refresh_token'],
                                path='/', max_age=SESSION_EXPIRED_SEC + DELTA_SEC,
                                secure=True, httponly=True, samesite='Lax')
        return response, 200
    elif http_code == 401:
        return jsonify({'error': 'No autorizado'}), 401
    else:
        return "Contenido no encontrado", 404

@main_bp.app_errorhandler(404)
def not_found(e):
    return render_template('error.html'), 404


@main_bp.app_errorhandler(500)
def server_error(e):
    return render_template('error.html'), 500
