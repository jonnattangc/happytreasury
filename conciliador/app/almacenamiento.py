import threading

import boto3

import config

_lock = threading.Lock()
_cliente = None


def _cliente_s3():
    global _cliente
    if _cliente is None:
        with _lock:
            if _cliente is None:
                _cliente = boto3.client('s3', region_name=config.AWS_REGION, endpoint_url=config.S3_ENDPOINT_URL)
    return _cliente


def descargar_pdf(bucket: str, key: str) -> bytes:
    respuesta = _cliente_s3().get_object(Bucket=bucket, Key=key)
    if int(respuesta.get('ContentLength') or 0) > config.MAX_PDF_BYTES:
        raise ValueError('La cartola supera el tamaño máximo permitido')
    return respuesta['Body'].read()
