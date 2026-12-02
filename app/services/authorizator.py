#!/usr/bin/python

import logging
import os
import time
import requests
from datetime import datetime


class Authorizator:

    def __init__(self):
        self.url_auth: str = os.environ.get('AUTH_URL', None )
        self.api_key: str = os.environ.get('AUTH_API_KEY', None )
        self.client_id: str = os.environ.get('AUTH_CLIENT_ID', None )

    def _auth_headers(self, token: str = None) -> dict:
        """Construye las cabeceras requeridas por sec-api."""
        headers = {
            'Content-Type': 'application/json',
            'x-api-key': self.api_key,
            'client-id': self.client_id,
        }
        if token:
            headers['Authorization'] = f"Bearer {str(token)}"
        return headers

    def _missing_config(self) -> bool:
        """Verifica que existan la URL, API key y client-id."""
        return not self.url_auth or not self.api_key or not self.client_id

    def login(self, request, username: str = None) -> tuple:
        """Login en sec-api; `username` reemplaza al del formulario (ej. usuario "tercero")."""
        m1 = time.monotonic()
        dataTx = {'message': 'NOK'}
        http_code = 500

        if self._missing_config():
            logging.error("ERROR login — url_auth, api_key o client_id ausentes")
            return dataTx, http_code

        request_tx = {
            'username': username or request.form.get('username'),
            'password': request.form.get('password')
        }
        logging.info(f"Request: usuario: {request_tx['username']} - password: **********")
        try:
            url = f"{self.url_auth}/login"
            headers_tx = self._auth_headers()
            response = requests.post(url, json=request_tx, headers=headers_tx, timeout=20)
            http_code = response.status_code
            dataTx = self._parse_json(response)
            if http_code != 200:
                logging.error(f"Response {http_code} : {dataTx}")
            else:
                logging.info("Login Ok...")
        except requests.exceptions.Timeout:
            logging.error("ERROR login: timeout")
            dataTx = {'message': 'Servicio de autenticación no responde'}
            http_code = 504
        except requests.exceptions.ConnectionError:
            logging.error("ERROR login: error de conexión")
            dataTx = {'message': 'Servicio de autenticación no disponible'}
            http_code = 503
        except requests.exceptions.RequestException as e:
            logging.error(f"ERROR login: {e}")
            dataTx = {'message': 'Error de comunicación con autenticación'}
            http_code = 502

        logging.info(f"Response Service Time: {time.monotonic() - m1:.3f} seg")
        return dataTx, http_code

    def validate(self, request) -> tuple:
        m1 = time.monotonic()
        dataTx = {'message': 'NOK'}
        http_code = 409

        if self._missing_config():
            logging.error("ERROR validate — url_auth, api_key o client_id ausentes")
            return dataTx, http_code

        access_token = request.cookies.get('access_token')
        refresh_token = request.cookies.get('refresh_token')

        if not access_token or not refresh_token:
            logging.error("Tokens ausentes")
            dataTx = {'message': 'Tokens ausentes'}
            http_code = 401
            return dataTx, http_code

        refresh: bool = False
        try:
            headers_tx = self._auth_headers(access_token)
            response = requests.get(f"{self.url_auth}/validate", headers=headers_tx, timeout=20)
            if response.status_code == 200:
                logging.info("Access token Ok...")
                dataTx = self._parse_json(response)
                dataTx['access_token'] = access_token
                dataTx['refresh_token'] = refresh_token
                http_code = 200
            elif response.status_code == 401:
                original_data = self._parse_json(response)
                logging.info(f"Access token expirado {original_data}, intentando refresh...")
                headers_tx = self._auth_headers(refresh_token)
                response = requests.get(f"{self.url_auth}/refresh", headers=headers_tx, timeout=20)
                http_code = response.status_code
                dataTx = self._parse_json(response)
                if http_code == 200:
                    logging.info("Refresh token Ok...")
                    refresh = True
                    # Preserva datos de usuario si el refresh no los devuelve.
                    for key in ('user', 'client'):
                        if key not in dataTx and key in original_data:
                            dataTx[key] = original_data[key]
                else:
                    logging.info(f"Refresh token expirado — acceso denegado: {dataTx}")
                    dataTx = {'message': f"Acceso denegado: {dataTx.get('message', 'token inválido')}"}
                    http_code = 401
            else:
                http_code = response.status_code
                dataTx = self._parse_json(response)

        except requests.exceptions.Timeout:
            logging.error("ERROR validate: timeout")
            dataTx = {'message': 'Servicio de autenticación no responde'}
            http_code = 504
        except requests.exceptions.ConnectionError:
            logging.error("ERROR validate: error de conexión")
            dataTx = {'message': 'Servicio de autenticación no disponible'}
            http_code = 503
        except requests.exceptions.RequestException as e:
            logging.error(f"ERROR validate: {e}")
            dataTx = {'message': 'Error de comunicación con autenticación'}
            http_code = 502

        dataTx['refresh'] = refresh

        logging.info(f"response service time: {time.monotonic() - m1:.3f} sec")
        return dataTx, http_code

    def logout(self, access_token: str) -> tuple:
        m1 = time.monotonic()
        dataTx = {'message': 'NOK'}
        http_code = 500

        if self._missing_config():
            logging.error("ERROR logout — url_auth, api_key o client_id ausentes")
            return dataTx, http_code

        try:
            headers_tx = self._auth_headers(access_token)
            response = requests.delete(f"{self.url_auth}/logout", headers=headers_tx, timeout=20)
            http_code = response.status_code
            dataTx = self._parse_json(response)
            logging.info(f"Response {http_code} : {dataTx}")
        except requests.exceptions.Timeout:
            logging.error("ERROR logout: timeout")
            dataTx = {'message': 'Servicio de autenticación no responde'}
            http_code = 504
        except requests.exceptions.ConnectionError:
            logging.error("ERROR logout: error de conexión")
            dataTx = {'message': 'Servicio de autenticación no disponible'}
            http_code = 503
        except requests.exceptions.RequestException as e:
            logging.error(f"ERROR logout: {e}")
            dataTx = {'message': 'Error de comunicación con autenticación'}
            http_code = 502

        logging.info(f"Time: {time.monotonic() - m1:.3f} sec")
        return dataTx, http_code

    @staticmethod
    def _parse_json(response) -> dict:
        """Parsea la respuesta JSON de forma segura."""
        try:
            return response.json()
        except ValueError:
            logging.error(f"Respuesta no es JSON válido: {response.text}")
            return {'message': 'Respuesta inesperada del servicio'}
