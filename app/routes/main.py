import logging
from flask import Blueprint, render_template, make_response, request, jsonify

from extensions import csrf
from services.authorizator import Authorizator
from services.checker import Checker
from services.transaction_service import TransactionService
from services.perfile_service import PerfileService


logger = logging.getLogger('HTTP')

main_bp = Blueprint('main', __name__)


@main_bp.post('/intranet')
@csrf.exempt
def intranet_page():
    authorizator = Authorizator()
    data_json, http_code = authorizator.validate(request)

    if http_code == 200 and data_json.get('refresh') is True:
        duration: int = int(data_json['expires_in'])
        response = make_response(render_template('home.html'))
        response.set_cookie('access_token', data_json['access_token'],
                            path='/', max_age=duration,
                            secure=True, httponly=True, samesite='Lax')
        response.set_cookie('refresh_token', data_json['refresh_token'],
                            path='/', max_age=duration,
                            secure=True, httponly=True, samesite='Lax')
        return response

    return jsonify(data_json), http_code


@main_bp.get('/movimientos')
@csrf.exempt
def get_movimientos():
    
    authorizator = Authorizator()
    _, http_code = authorizator.validate(request)
    if http_code != 200:
        return jsonify({'error': 'No autorizado'}), 401

    page = max(1, request.args.get('page', 1, type=int))
    trx_service = TransactionService()
    data = trx_service.get_transacciones(page=page, per_page=10)
    return jsonify(data), 200


@main_bp.app_errorhandler(404)
def not_found(e):
    return render_template('error.html'), 404


@main_bp.app_errorhandler(500)
def server_error(e):
    return render_template('error.html'), 500
