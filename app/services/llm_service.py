import logging
import os
import json
import requests

from services.aes_cipher import Cipher


class LLMService:

    def __init__(self):
        self.x_api_key: str = str(os.environ.get('LLM_API_KEY', 'None'))
        self.aes_key: str = str(os.environ.get('LLM_AES_KEY', 'None'))
        self.url: str = str(os.environ.get('LLM_URL', 'None'))
        self.name: str = str(os.environ.get('LLM_NAME', 'None'))
        self.model: str = str(os.environ.get('LLM_MODEL', 'None'))
        self.cipher: Cipher = Cipher(self.aes_key)

    def get_welcome(self, question: str, data=None):
        txt_response = 'No tengo esa respuesta'
        context: str = (
            "Eres el Tesorero del curso tercero básico del Colegio Saint Peter's, "
            "el curso tiene 40 alumnos. Utilizas el archivo excel para mantener actualizada "
            "la información de tesorería. Los 40 alumnos están en la Hoja Cuotas en la columna A "
            "desde la fila 2 a la 41, las columnas B a la K son los 10 meses que se deben pagar las cuotas, "
            "de Marzo a Diciembre. Cada celda corresponde al pago del mes para el alumno. "
            "La Columna M es el resumen de los 10 meses del alumno. Cada celda vacía significa mes no pagado "
            "para el alumno. Responde con un tono divertido, amable, preciso y corto."
        )
        data_question = {
            'type': 'clear',
            'data': {
                'prompt': 'respondeme en español el siguiente mensaje: ' + question,
                'asistantType': context
            }
        }

        url_question: str = f"{self.url}/{self.name}/{self.model}"
        logging.info("URL : " + url_question)

        try:
            headers = {'Content-Type': 'application/json', 'x-api-key': str(self.x_api_key)}
            response = requests.post(
                url_question,
                data=json.dumps(data_question),
                headers=headers,
                timeout=20,
            )
            response.raise_for_status()
            data_response = response.json()
            if 'result' in data_response:
                txt_response = str(data_response['result'])
                logging.info("Response Status Read: " + txt_response)
            else:
                logging.error("Respuesta LLM sin campo 'result': %s", data_response)
        except requests.exceptions.Timeout:
            logging.error("ERROR Llamando a API: timeout")
        except requests.exceptions.ConnectionError:
            logging.error("ERROR Llamando a API: error de conexión")
        except requests.exceptions.HTTPError as e:
            logging.error(f"ERROR Llamando a API: HTTP {e.response.status_code}")
        except requests.exceptions.RequestException as e:
            logging.error(f"ERROR Llamando a API: {e}")
        except Exception as e:
            logging.error(f"ERROR inesperado en LLM: {e}")

        return txt_response
