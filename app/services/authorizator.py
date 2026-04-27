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

    def login(self, request) -> tuple:
        m1 = time.monotonic()
        dataTx = {'message': 'NOK'}
        http_code = 500

        if not self.url_auth or not self.api_key:
            return dataTx, http_code

        request_tx = {
            'username': request.form.get('username'),
            'password': request.form.get('password')
        }
        logging.info(f"Request: usuario: {request_tx['username']} - password: **********")
        try:
            url = f"{self.url_auth}/login"
            headers_tx = {'Content-Type': 'application/json', 'x-api-key': self.api_key}
            response = requests.post(url, json=request_tx, headers=headers_tx, timeout=20)
            dataTx = response.json()
            http_code = response.status_code
            if http_code != 200:
                logging.error(f"Response {http_code} : {dataTx}")
            else:
                logging.info("Login Ok...")
        except Exception as e:
            logging.error(f"ERROR login: {e}")

        logging.info(f"Response Service Time: {time.monotonic() - m1:.3f} seg")
        return dataTx, http_code

    def validate(self, request) -> tuple:
        m1 = time.monotonic()
        dataTx = {'message': 'NOK'}
        http_code = 409

        if not self.url_auth or not self.api_key:
            logging.error("ERROR validate — url_auth o api_key ausentes")
            return dataTx, http_code

        access_token = request.cookies.get('access_token')
        refresh_token = request.cookies.get('refresh_token')

        if not access_token or not refresh_token:
            logging.error(f"Tokens ausentes")
            dataTx = {'message': 'Tokens ausentes'}
            return dataTx, http_code

        refresh : bool = False
        try:
            headers_tx = {
                'Content-Type': 'application/json',
                'x-api-key': self.api_key,
                'Authorization': f"Bearer {str(access_token)}",
            }
            response = requests.get(f"{self.url_auth}/validate", headers=headers_tx, timeout=20)
            if response.status_code == 200:
                logging.info(f"Access token Ok...")
                dataTx = response.json()
                dataTx['access_token'] = access_token
                dataTx['refresh_token'] = refresh_token
                refresh = False
                http_code = 200
            elif response.status_code == 401:
                dataTx = response.json()
                logging.info(f"Access token expirado {dataTx}, intentando refresh...")
                headers_tx['Authorization'] = f"Bearer {str(refresh_token)}"
                response = requests.get(f"{self.url_auth}/refresh", headers=headers_tx, timeout=20)
                dataTx = response.json()
                http_code = response.status_code
                if http_code == 200:
                    logging.info(f"Refresh token Ok...")
                    refresh = True
                else:
                    refresh = False
                    logging.info(f"Refresh token expirado — acceso denegado: {dataTx}")
                    dataTx = {'message': f"Acceso denegado: {dataTx['message']}"}
                    http_code = 401
            else:
                dataTx = response.json()
                http_code = response.status_code

            # logging.info(f"Response {http_code} : {dataTx}")
        except Exception as e:
            logging.error(f"ERROR validate: {e}")

        dataTx['refresh'] = refresh

        logging.info(f"response service time: {time.monotonic() - m1:.3f} sec")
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
