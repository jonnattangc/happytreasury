import logging
import os
import json
import requests

from services.aes_cipher import Cipher

LLM_TIMEOUT_SECONDS = 60


class LLMService:

    def __init__(self):
        self.x_api_key: str = str(os.environ.get('LLM_API_KEY', 'None'))
        self.aes_key: str = str(os.environ.get('LLM_AES_KEY', 'None'))
        self.url: str = str(os.environ.get('LLM_URL', 'None'))
        self.name: str = str(os.environ.get('LLM_NAME', 'None'))
        self.model: str = str(os.environ.get('LLM_MODEL', 'None'))
        self.cipher: Cipher = Cipher(self.aes_key)

    def _course_context(self, apoderado: dict | None = None) -> str:
        context = (
            "Eres tesorero del curso. No inventes nombres, pagos, montos ni fechas que no estén disponibles. "
            "Si la pregunta requiere datos que no tienes, dilo claramente y pide la información necesaria."
        )
        return context + self._contexto_apoderado(apoderado)

    @staticmethod
    def _contexto_apoderado(apoderado: dict | None) -> str:
        """Quién pregunta y de qué alumno(s) es apoderado, para resolver 'mi hijo/hija'."""
        if not apoderado:
            return ''
        nombres = [
            str(alumno.get('nombre', '')).strip()
            for alumno in apoderado.get('alumnos', [])
            if str(alumno.get('nombre', '')).strip()
        ]
        nombre = str(apoderado.get('nombre', '')).strip()
        parentesco = str(apoderado.get('parentesco', '')).strip() or 'apoderado(a)'
        texto = f" La persona que pregunta es {nombre}" if nombre else " La persona que pregunta"
        if not nombres:
            return texto + " y es apoderado(a) del curso."
        if len(nombres) == 1:
            return (texto + f", {parentesco} del alumno(a) {nombres[0]}. "
                    f"Si pregunta por su hijo o hija, se refiere a {nombres[0]}.")
        lista = f"{', '.join(nombres[:-1])} y {nombres[-1]}"
        return (texto + f", {parentesco} de los alumnos {lista}. "
                "Si pregunta por su hijo o hija sin decir cuál, pregúntale a quién se refiere.")

    def ask(self, question: str, data=None, history=None, apoderado: dict | None = None):
        txt_response = 'No tengo esa respuesta'
        context = self._course_context(apoderado)
        history_lines = []
        for item in (history or [])[-10:]:
            if not isinstance(item, dict):
                continue
            role = 'Persona' if item.get('role') == 'user' else 'Asistente'
            content = str(item.get('content', '')).strip()
            if content:
                history_lines.append(f'{role}: {content[:2000]}')
        # se agrega la historia al prompt
        history_text = '\n'.join(history_lines)

        prompt = (
            'Responde la siguiente pregunta de la persona usuaria. '
            'Usa el historial solo para mantener la continuidad de la conversación.\n'
        )
        if history_text:
            prompt += f'Historial reciente:\n{history_text}\n\n'
        prompt += f'Pregunta actual: {question}'
        data_question = {
            'type': 'clear',
            'data': {
                'prompt': prompt,
                'assistantType': context,
                'useRAG': True,
                'systemId' : '11111111-1111-4111-8111-111111111111' #'b7f5ce21-677b-4d24-bf23-62224233dbac',
            }
        }

        url_question: str = f"{self.url}/{self.name}/{self.model}"
        logging.info("URL : " + url_question)
        logging.info(f" Question: {str(data_question)}")
        try:
            headers = {'Content-Type': 'application/json', 'x-api-key': str(self.x_api_key)}
            response = requests.post(
                url_question,
                data=json.dumps(data_question),
                headers=headers,
                timeout=LLM_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            data_response = response.json()
            result_value = data_response.get('result', data_response.get('answer'))
            if result_value is not None and str(result_value).strip():
                txt_response = str(result_value)
                logging.info("Response Status Read: " + txt_response)
            else:
                logging.error("Respuesta LLM sin contenido reconocible: %s", data_response)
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

    def get_welcome(self, question: str, data=None, apoderado: dict | None = None):
        return self.ask(question, data=data, apoderado=apoderado)
