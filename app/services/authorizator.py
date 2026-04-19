#!/usr/bin/python
import logging
import os
import time
import requests
from datetime import datetime


class Authorizator:

    def __init__(self):
        self.url_auth: str = os.environ.get('AUTH_URL')
        self.api_key: str = os.environ.get('AUTH_API_KEY')

    def login(self, request) -> tuple:
        m1 = time.monotonic()
        dataTx = {'message': 'NOK'}
        http_code = 500

        if not self.url_auth or not self.api_key:
            return dataTx, http_code

        request_tx = {
            'username': request.form.get('username'),
            'password': request.form.get('password'),
        }
        logging.info(f"Request: {request_tx}")

        try:
            url = f"{self.url_auth}/login"
            headers_tx = {'Content-Type': 'application/json', 'x-api-key': self.api_key}
            response = requests.post(url, json=request_tx, headers=headers_tx, timeout=20)
            dataTx = response.json()
            http_code = response.status_code
            logging.info(f"Response {http_code} : {dataTx}")
        except Exception as e:
            logging.error(f"ERROR login: {e}")

        logging.info(f"Time: {time.monotonic() - m1:.3f} seg")
        return dataTx, http_code

    def validate(self, request) -> tuple:
        m1 = time.monotonic()
        dataTx = {'message': 'NOK'}
        http_code = 409

        if not self.url_auth or not self.api_key:
            return dataTx, http_code

        access_token = request.cookies.get('access_token')
        refresh_token = request.cookies.get('refresh_token')

        if not access_token or not refresh_token:
            logging.info(f"Tokens ausentes")
            dataTx = {'message': 'Tokens ausentes'}
            return dataTx, http_code

        refresh = False
        try:
            headers_tx = {
                'Content-Type': 'application/json',
                'x-api-key': self.api_key,
                'Authorization': f"Bearer {str(access_token)}",
            }
            response = requests.get(f"{self.url_auth}/validate", headers=headers_tx, timeout=20)

            if response.status_code == 200:
                dataTx = response.json()
                http_code = 200
            elif response.status_code == 401:
                logging.info("Access token expirado — intentando refresh")
                headers_tx['Authorization'] = f"Bearer {str(refresh_token)}"
                response = requests.get(f"{self.url_auth}/refresh", headers=headers_tx, timeout=20)
                dataTx = response.json()
                http_code = response.status_code
                if response.status_code == 200:
                    refresh = True
                else:
                    refresh = False
                    logging.info(f"Refresh token expirado — acceso denegado: {dataTx}")
                    dataTx = {'message': 'Refresh token expirado — acceso denegado'}
                    http_code = 401
            else:
                dataTx = response.json()
                http_code = response.status_code

            logging.info(f"Response {http_code} : {dataTx}")
        except Exception as e:
            logging.error(f"ERROR validate: {e}")

        if refresh:
            dataTx['refresh'] = True

        logging.info(f"Time: {time.monotonic() - m1:.3f} sec")
        return dataTx, http_code

    def logout(self, access_token: str) -> tuple:
        m1 = time.monotonic()
        dataTx = {'message': 'NOK'}
        http_code = 500

        if not self.url_auth or not self.api_key:
            return dataTx, http_code

        try:
            headers_tx = {
                'Content-Type': 'application/json',
                'x-api-key': self.api_key,
                'Authorization': f"Bearer {access_token}",
            }
            response = requests.delete(f"{self.url_auth}/logout", headers=headers_tx, timeout=20)
            dataTx = response.json()
            http_code = response.status_code
            logging.info(f"Response {http_code} : {dataTx}")
        except Exception as e:
            logging.error(f"ERROR logout: {e}")

        logging.info(f"Time: {time.monotonic() - m1:.3f} sec")
        return dataTx, http_code
