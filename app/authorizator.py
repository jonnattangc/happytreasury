#!/usr/bin/python

try:
    import logging
    import sys
    import os
    import requests
    import time
    import json
    from datetime import datetime, timedelta
except ImportError:
    logging.error(ImportError)
    print((os.linesep * 2).join(['[coordinator] Error al buscar los modulos:',
       str(sys.exc_info()[1]), 'Debes Instalarlos para continuar', 'Deteniendo...']))
    sys.exit(-2)

############################# Configuraci'on de Coordinador ################################

class Authorizator() :
    
    url_auth : str = os.environ.get('AUTH_URL', None)
    api_key : str = os.environ.get('AUTH_API_KEY', None)

    def login( self, request ) -> dict :

        #logging.info("# Reciv Header: " + str(request.headers) )
        #logging.info("# Reciv Data :\n" + str(request.data) )
        #logging.info("# Reciv Form :\n" + str(request.form) )
        #logging.info("# Reciv Cookies :\n" + str(request.cookies) )

        m1 = time.monotonic()
        dataTx = {'message': 'NOK'}
        http_code = 500
        
        if self.url_auth == None or self.api_key == None :
            return dataTx, http_code

        request_tx = {
            'username' : request.form.get('username'),
            'password' : request.form.get('password')
        }

        logging.info(f"Request: {request_tx}")

        response = {}
        try :
            url = f"{self.url_auth}/login"
            headers_tx = {'Content-Type': 'application/json','x-api-key': self.api_key }
            response = requests.post(url, json = request_tx, headers = headers_tx, timeout = 20)
        except Exception as e:
            print("ERROR POST:", e)

        if response.status_code != None :
            dataTx = response.json()
            logging.info(f"Response {response.status_code} : {dataTx}")
            http_code = response.status_code
        
        logging.info(f"Time: {time.monotonic() - m1} seg")

        return dataTx, http_code

    def validate( self, request ) -> dict :
        #logging.info("# Reciv Header: " + str(request.headers) )
        #logging.info("# Reciv Data :\n" + str(request.data) )
        #logging.info("# Reciv Form :\n" + str(request.form) )
        #logging.info("# Reciv Cookies :\n" + str(request.cookies) )
        m1 = time.monotonic()
        dataTx = {'message': 'NOK'}
        http_code = 409
        refresh : bool = False
        
        if self.url_auth == None or self.api_key == None :
            return dataTx, http_code
        access_token = request.cookies.get('access_token')
        refresh_token = request.cookies.get('refresh_token')
        
        if (access_token == None or access_token == "") and (refresh_token == None or refresh_token == "") :
            logging.info(f"----> Ojo: Refresh Token '{refresh_token}' no parece valido")
            return dataTx, http_code

        response = {}
        try :
            url = f"{self.url_auth}/validate"
            headers_tx = { 
                'Content-Type': 'application/json', 
                'x-api-key': self.api_key,
                'Authorization': f"Bearer {access_token}"
            }
            response = requests.get(url, headers = headers_tx, timeout = 20)
            if response.status_code != None :
                if response.status_code == 200 :
                    dataTx = response.json()
                    logging.info(f"Response {response.status_code} : {dataTx}")
                    http_code = response.status_code
                elif response.status_code == 401 :
                    logging.info(f"Response {response.status_code} ... se intenta refresh token")
                    
                    url = f"{self.url_auth}/refresh"
                    headers_tx = { 
                        'Content-Type': 'application/json', 
                        'x-api-key': self.api_key,
                        'Authorization': f"Bearer {refresh_token}"
                    }
                    
                    response = requests.get(url, headers = headers_tx, timeout = 20)
                    if response.status_code == 200 :
                        refresh = True
                        dataTx = response.json()
                        logging.info(f"Refresh Response {response.status_code} : {dataTx}")
                        http_code = response.status_code
                    else :
                        dataTx = response.json()
                        logging.info(f"Refresh Response {response.status_code} : {dataTx}")
                        http_code = response.status_code
                else :
                    dataTx = response.json()
                    logging.info(f"Response {response.status_code} : {dataTx}")
                    http_code = response.status_code
        except Exception as e:
            print("ERROR POST:", e)
        logging.info(f"Time: {time.monotonic() - m1} sec")

        if refresh == True :
            dataTx['refresh'] = refresh
            
        return dataTx, http_code



    def logout( self, access_token ) :
        
        m1 = time.monotonic()
        dataTx = {'message': 'NOK'}
        http_code = 500
        
        if self.url_auth == None or self.api_key == None :
            return dataTx, http_code

        response = {}
        try :
            url = f"{self.url_auth}/logout"
            headers_tx = { 
                'Content-Type': 'application/json', 
                'x-api-key': self.api_key,
                'Authorization': f"Bearer {access_token}"
            }
            response = requests.delete(url, headers = headers_tx, timeout = 20)

        except Exception as e:
            print("ERROR POST:", e)

        if response.status_code != None :
            dataTx = response.json()
            logging.info(f"Response {response.status_code} : {dataTx}")
            http_code = response.status_code
        
        logging.info(f"Time: {time.monotonic() - m1} sec")

        return dataTx, http_code
