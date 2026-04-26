import logging
import os
import time
import pymysql.cursors
import requests
import json
from datetime import datetime
from services.aes_cipher import Cipher
class LLMService:
    db = None
    
    x_api_key : str = str(os.environ.get('LLM_API_KEY','None'))
    aes_key : str = str(os.environ.get('LLM_AES_KEY','None')) 
    url : str = str(os.environ.get('LLM_URL','None'))
    name : str = str(os.environ.get('LLM_NAME','None'))
    model : str = str(os.environ.get('LLM_MODEL','None'))
    cipher : Cipher = Cipher(aes_key)

    def __init__(self):
        try:
            host: str = os.environ.get('HOST_BD')
            port: int = int(os.environ.get('PORT_BD', -1))
            user_bd: str = os.environ.get('USER_BD')
            pass_bd: str = os.environ.get('PASS_BD')
            eschema: str = os.environ.get('SCHEMA_BD')

            self.db = pymysql.connect(
                host=host, port=port, user=user_bd, password=pass_bd,
                database=eschema, cursorclass=pymysql.cursors.DictCursor,
            )
        except Exception as e:
            logging.error(f"ERROR BD: {e}")
            self.db = None

    def __del__(self):
        if self.db is not None:
            self.db.close()

    def get_welcome(self, question: str, data = None):
        txt_response = 'No tengo esa respuesta'
        context : str = "Eres el Tesorero del curso tercero básico del Colegio Saint Peter's, el curso tiene 40 alumno. Utilizas el archivo excel para mantener actualizada la información de tesorería. Los 40 alumnos están en la Hoja Cuotas en la comlumna A desde la fila 2 a la 41, las columnas B a la K son los 10 meses que se deben pagar las cuotas, de Marzo a Diciembre. Cada celda corresponde al pago del mes para el alumno. La Columna M es el resumen de los 10 meses del alumno. Cada celda vacia significa mes no pagado para el alumno. Responde con un un tono divertido, amable, preciso y corto"
        data_question = {
            'type': 'clear',
            'data': {
                'prompt': 'respondeme en español el siguiente mensaje: ' + question,
                'asistantType': context
            }
        }

        url_question: str = self.url + '/' + str(self.name) + '/' + str(self.model)
        logging.info("URL : " + url_question )

        try :
            headers = {'Content-Type': 'application/json', 'x-api-key': str(self.x_api_key) }
            response = requests.post(url_question, data = json.dumps(data_question), headers = headers, timeout = 20)
            data_response = response.json()
            if response.status_code != None and response.status_code == 200 :
                data_response = response.json()
                logging.info("Response Status Read: " + str( data_response['result'] ) )
                txt_response = str(data_response['result'])
            else:
               logging.error("Response Status Read: " + str(response) ) 
               logging.error("Response Status Data: " + str(response.json()) ) 

        except Exception as e:
            print("ERROR Llamando a API:", e)

        return txt_response
