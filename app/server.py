#!/usr/bin/python

try:
    import logging
    import sys
    import os
    import time
    import requests
    import json
    from datetime import datetime, timedelta

    from flask_cors import CORS
    from flask_wtf.csrf import CSRFProtect, CSRFError
    from flask import Flask, render_template, abort, make_response, request, redirect, jsonify, send_from_directory

    from authorizator import Authorizator

except ImportError:

    logging.error(ImportError)
    print((os.linesep * 2).join(['[http-server] Error al buscar los modulos:',
                                 str(sys.exc_info()[1]), 'Debes Instalarlos para continuar', 'Deteniendo...']))
    sys.exit(-2)


############################# Configuraci'on de Registro de Log  ################################
FORMAT = '%(asctime)s %(levelname)s : %(message)s'
root = logging.getLogger()
root.setLevel(logging.INFO)
formatter = logging.Formatter(FORMAT)
handler = logging.StreamHandler(sys.stdout)
handler.setLevel(logging.INFO)
handler.setFormatter(formatter)
root.addHandler(handler)
logger = logging.getLogger('HTTP')

# ===============================================================================
# variables globales
# ===============================================================================
ROOT_DIR = os.path.dirname(__file__)
SECRET_CSRF : str = os.environ.get('SECRET_KEY_CSRF', None)
CF_SECRET : str = os.environ.get('CLOUDFLARE_SECRET', None)
CF_KEY : str = os.environ.get('CLOUDFLARE_SITE_KEY', None)

app = Flask(__name__)

app.config.update( DEBUG=False, SECRET_KEY = str(SECRET_CSRF), )

csrf = CSRFProtect()
csrf.init_app(app)

cors = CORS(app, origins=[
    "https://dev.jonnattan.com", 
    "https://api.jonnattan.cl",
    "https://www.jonna.cl",
    "https://www.jonnattan.cl",
    "https://api.jonna.cl",
    "https://docs.jonna.cl",
    "https://docs.jonnattan.cl"])

#===============================================================================
# Se checkea el estado del servidor completo para reportar
#===============================================================================

def login_process( error_msg : str = None , success_msg : str = None ) :
    # logger.info(f"login_process {CF_KEY}")
    response = make_response( render_template( 'login.html', site_key = CF_KEY, username='jonnattan', passwd='wsxzaq123', error_msg=error_msg, success_msg=success_msg ) )
    response.set_cookie( 'access_token', '', path='/', max_age=0 )
    response.set_cookie( 'refresh_token', '', path='/', max_age=0)
    return response

@app.after_request
def add_security_headers(response):
    csp_policy = (
        "default-src 'self'; "
        "script-src 'self' https://challenges.cloudflare.com https://static.cloudflareinsights.com; "
        "script-src-elem 'self' 'unsafe-inline' https://challenges.cloudflare.com https://static.cloudflareinsights.com; "
        "frame-src 'self' https://challenges.cloudflare.com; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "connect-src 'self' https://cloudflareinsights.com; "
        "font-src 'self' https://fonts.gstatic.com;"
    )
    response.headers['Content-Security-Policy'] = csp_policy
    return response

@app.post('/login/captcha')
@csrf.exempt
def captcha():
    request_data = request.get_json()
    token = request_data['token']

    remoteip = request.headers.get('CF-Connecting-IP') or \
               request.headers.get('X-Forwarded-For') or \
               request.remote_addr
    logger.info(f"captcha {token} desde {remoteip}")
    url = 'https://challenges.cloudflare.com/turnstile/v0/siteverify'
    data = {
        'secret': CF_SECRET,
        'response': token,
        'remoteip': remoteip
    }
    try:
        response = requests.post(url, data=data, timeout=10)
        response.raise_for_status()
        validation = response.json()
        if validation['success']:
            return jsonify({'status': 'success', 'message': 'Form submitted successfully'})
        else:
            return jsonify({
                'status': 'error',
                'message': 'Verification failed',
                'errors': validation['error-codes']
            }), 400
    except requests.RequestException as e:
        print(f"Turnstile validation error: {e}")
        return {'success': False, 'error-codes': ['internal-error']}

    return jsonify({'success': False, 'error-codes': ['internal-error']}), 500

@app.route('/home', methods=['POST', 'GET'])
def home():
    authorizator = Authorizator()
    data_json, http_code = authorizator.login( request )
    del authorizator
    
    if http_code == 200 :
        name : str = str(data_json['user']['realname'])
        company : str = str(data_json['client']['company'])
        duration : int = int(data_json["expires_in"])
        response = make_response( render_template( 'home.html', name=name, role=company ) )
        response.set_cookie( 'session', '', path='/', max_age=0 )
        response.set_cookie( 'access_token', data_json["access_token"], path='/', max_age=duration, secure=True, httponly=True, samesite='Lax' )
        response.set_cookie( 'refresh_token', data_json["refresh_token"], path='/', max_age=duration, secure=True, httponly=True, samesite='Lax' )
        return response
    else:
        message : str = str(data_json["message"])
        return login_process( error_msg=message )

@app.get('/login')
@csrf.exempt
def login_page() :
    return login_process()

@app.get('/logout')
@csrf.exempt
def logout_page() :
    access_token = request.cookies.get('access_token')
    authorizator = Authorizator()
    data_json, http_code = authorizator.logout( access_token )
    del authorizator
    message : str = "Su session ha sido cerrada"
    if http_code == 200 :
        message : str = str(data_json["message"])
    else :
        logger.error(f"Error al cerrar sesion: {data_json}")
    return login_process( success_msg=message )

@app.post('/intranet')
@csrf.exempt
def intranet_page() :
    authorizator = Authorizator()
    data_json, http_code = authorizator.validate( request )
    del authorizator
    if http_code == 200 :
        if "refresh" in data_json and data_json["refresh"] == True :
            duration : int = int(data_json["expires_in"])
            response = make_response( render_template( 'home.html' ) )
            response.set_cookie( 'access_token', data_json["access_token"], path='/', max_age=duration, secure=True, httponly=True, samesite='Lax' )
            response.set_cookie( 'refresh_token', data_json["refresh_token"], path='/', max_age=duration, secure=True, httponly=True, samesite='Lax' )
            return response
        else :
            return jsonify( data_json ), http_code
    else :
        return jsonify( data_json ), http_code

@app.errorhandler(CSRFError)
def handle_csrf_error(e):
    response = make_response( render_template( 'login.html', username='jonnattan', passwd='wsxzaq123', error_msg="Su session ha sido cerrada" ) )
    response.set_cookie( 'access_token', '', path='/', max_age=0, secure=True, httponly=True )
    response.set_cookie( 'refresh_token', '', path='/', max_age=0, secure=True, httponly=True )
    return response

# ===============================================================================
# Metodo Principal que levanta el servidor
# ===============================================================================
if __name__ == "__main__":
    listenPort = 8078
    logger.info("ROOT_DIR: " + ROOT_DIR)
    logger.info("ROOT_DIR: " + app.root_path)
    if(len(sys.argv) == 1):
        logger.error("Se requiere el puerto como parametro")
        exit(0)
    try:
        logger.info("Server listen at: " + sys.argv[1])
        listenPort = int(sys.argv[1])
        # app.run( ssl_context='adhoc', host='0.0.0.0', port=listenPort, debug=True)
        # app.run( ssl_context=('cert_jonnattan.pem', 'key_jonnattan.pem'), host='0.0.0.0', port=listenPort, debug=True)
        app.run( host='0.0.0.0', port=listenPort, debug=True)
    except Exception as e:
        print("ERROR MAIN:", e)

    logging.info("PROGRAM FINISH")
