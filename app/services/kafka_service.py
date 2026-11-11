import json
import logging
import os
import re
import threading

logger = logging.getLogger('KAFKA')

KAFKA_BOOTSTRAP_SERVERS = os.getenv('KAFKA_BOOTSTRAP_SERVERS', '').strip()
KAFKA_TOPIC_PREFIX = os.getenv('KAFKA_TOPIC_PREFIX', 'happytreasury').strip().strip('.')
KAFKA_TIMEOUT_SEG = int(os.getenv('KAFKA_TIMEOUT_SEG', 15))

# Tipos de procesamiento: cada uno publica en su propio tópico dedicado.
TIPO_CONCILIAR = 'conciliar'
TIPOS_PROCESAMIENTO = (TIPO_CONCILIAR,)

_PATRON_TIPO = re.compile(r'^[a-z0-9_-]+$')
_lock = threading.Lock()
_productor = None


def topico_para(tipo: str) -> str:
    """Tópico dedicado del tipo: KAFKA_TOPIC_<TIPO> si está definido, si no <prefijo>.<tipo>."""
    if tipo not in TIPOS_PROCESAMIENTO or not _PATRON_TIPO.fullmatch(tipo):
        raise ValueError(f'Tipo de procesamiento desconocido: {tipo}')
    especifico = os.getenv(f'KAFKA_TOPIC_{tipo.upper()}', '').strip()
    return especifico or f'{KAFKA_TOPIC_PREFIX}.{tipo}'


def configurado() -> bool:
    return bool(KAFKA_BOOTSTRAP_SERVERS)


def _obtener_productor():
    global _productor
    if _productor is None:
        with _lock:
            if _productor is None:
                from kafka import KafkaProducer
                opciones = {
                    'bootstrap_servers': [s.strip() for s in KAFKA_BOOTSTRAP_SERVERS.split(',') if s.strip()],
                    'value_serializer': lambda valor: json.dumps(valor, ensure_ascii=False).encode('utf-8'),
                    'key_serializer': lambda clave: str(clave).encode('utf-8'),
                    'acks': 'all',
                    'retries': 3,
                }
                protocolo = os.getenv('KAFKA_SECURITY_PROTOCOL', '').strip()
                if protocolo:
                    opciones['security_protocol'] = protocolo
                    if protocolo.startswith('SASL'):
                        opciones['sasl_mechanism'] = os.getenv('KAFKA_SASL_MECHANISM', 'PLAIN')
                        opciones['sasl_plain_username'] = os.getenv('KAFKA_SASL_USERNAME')
                        opciones['sasl_plain_password'] = os.getenv('KAFKA_SASL_PASSWORD')
                _productor = KafkaProducer(**opciones)
    return _productor


def publicar(tipo: str, clave: str, mensaje: dict) -> str:
    """Publica en el tópico dedicado del tipo y espera la confirmación del broker."""
    topico = topico_para(tipo)
    _obtener_productor().send(
        topico, key=clave, value=mensaje,
        headers=[('processing_type', tipo.encode('utf-8'))],
    ).get(timeout=KAFKA_TIMEOUT_SEG)
    logger.info(f'Mensaje {tipo} publicado en {topico}')
    return topico
