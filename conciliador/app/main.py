"""Conciliador: consume solicitudes del tópico <prefijo>.conciliar y concilia cartolas contra Trx.

Entrega al-menos-una-vez: el offset se confirma solo cuando la solicitud quedó registrada en
la BD (conciliada o con error). Si la BD no está disponible para registrar el resultado, se
vuelve al mismo offset y se reintenta más tarde.
"""
import json
import logging
import signal
import sys
import time

from kafka import KafkaConsumer, TopicPartition, OffsetAndMetadata

import config
from conciliacion import procesar, marcar_error, SolicitudInvalida

logging.basicConfig(
    level=config.LOG_LEVEL,
    format='%(asctime)s %(levelname)s [%(name)s] %(message)s',
    stream=sys.stdout,
)
logger = logging.getLogger('CONCILIADOR')
logging.getLogger('kafka').setLevel(logging.WARNING)

ESPERA_REINTENTO_SEG = 30
_detener = False


def _al_recibir_senal(signum, _frame):
    global _detener
    logger.info(f'Señal {signum} recibida; se detiene al terminar el mensaje en curso')
    _detener = True


def _crear_consumidor() -> KafkaConsumer:
    if not config.KAFKA_BOOTSTRAP_SERVERS:
        raise SystemExit('Falta KAFKA_BOOTSTRAP_SERVERS')
    opciones = {
        'bootstrap_servers': config.KAFKA_BOOTSTRAP_SERVERS,
        'group_id': config.KAFKA_GROUP_ID,
        'enable_auto_commit': False,
        'auto_offset_reset': 'earliest',
        'max_poll_records': 1,
        # Una cartola grande puede tardar; evita rebalanceos durante el proceso.
        'max_poll_interval_ms': 15 * 60 * 1000,
        'key_deserializer': lambda clave: clave.decode('utf-8') if clave else None,
    }
    if config.KAFKA_SECURITY_PROTOCOL:
        opciones['security_protocol'] = config.KAFKA_SECURITY_PROTOCOL
        if config.KAFKA_SECURITY_PROTOCOL.startswith('SASL'):
            opciones['sasl_mechanism'] = config.KAFKA_SASL_MECHANISM
            opciones['sasl_plain_username'] = config.KAFKA_SASL_USERNAME
            opciones['sasl_plain_password'] = config.KAFKA_SASL_PASSWORD
    consumidor = KafkaConsumer(**opciones)
    consumidor.subscribe([config.KAFKA_TOPIC])
    return consumidor


def _decodificar(valor: bytes) -> dict:
    try:
        mensaje = json.loads(valor.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise SolicitudInvalida(f'Mensaje no es JSON: {error}') from error
    if not isinstance(mensaje, dict):
        raise SolicitudInvalida('Mensaje no es un objeto JSON')
    return mensaje


def manejar(valor: bytes) -> bool:
    """Procesa un mensaje. True si quedó resuelto (se puede confirmar el offset)."""
    mensaje: dict = {}
    try:
        mensaje = _decodificar(valor)
        for intento in range(1, config.MAX_INTENTOS + 1):
            try:
                procesar(mensaje)
                return True
            except SolicitudInvalida:
                raise
            except Exception as error:
                logger.warning(f'Intento {intento}/{config.MAX_INTENTOS} fallido: {type(error).__name__}: {error}')
                if intento == config.MAX_INTENTOS:
                    raise
                time.sleep(2 ** intento)
    except Exception as error:
        logger.exception('No se pudo conciliar la solicitud')
        try:
            marcar_error(mensaje, f'{type(error).__name__}: {error}')
            return True
        except Exception:
            logger.exception('No se pudo registrar el error en la BD; se reintentará el mensaje')
            return False
    return True


def main() -> None:
    signal.signal(signal.SIGTERM, _al_recibir_senal)
    signal.signal(signal.SIGINT, _al_recibir_senal)
    consumidor = _crear_consumidor()
    logger.info(f'Escuchando {config.KAFKA_TOPIC} (grupo {config.KAFKA_GROUP_ID}, Trx en {config.SCHEMA_TRX})')
    try:
        while not _detener:
            lotes = consumidor.poll(timeout_ms=1000)
            for particion, registros in lotes.items():
                for registro in registros:
                    logger.info(f'Mensaje {particion.topic}[{particion.partition}]@{registro.offset} (tenant={registro.key})')
                    if manejar(registro.value):
                        consumidor.commit({particion: OffsetAndMetadata(registro.offset + 1, '', -1)})
                    else:
                        consumidor.seek(TopicPartition(particion.topic, particion.partition), registro.offset)
                        time.sleep(ESPERA_REINTENTO_SEG)
                        break
                if _detener:
                    break
    finally:
        consumidor.close()
        logger.info('Conciliador detenido')


if __name__ == '__main__':
    main()
