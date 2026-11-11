import hashlib
import hmac
import json
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

from services.configuration_service import ConfigurationService, CONFIGURATION_DATABASE
from services.database import get_db_connection
from services import kafka_service

logger = logging.getLogger('CONCILIACION')

CLAVE_MAESTRA = os.getenv('CLAVE_MAESTRA_CONCILIACION', '')
S3_BUCKET = os.getenv('S3_BUCKET_CONCILIACION', '').strip()
# Carpeta dentro del bucket donde se guardan las cartolas.
S3_PREFIX = os.getenv('S3_PREFIX_CONCILIACION', 'happytreasury/contiliacionesfiles').strip().strip('/')
S3_ENDPOINT_URL = os.getenv('S3_ENDPOINT_URL', '').strip() or None
AWS_REGION = os.getenv('AWS_REGION', '').strip() or None
LIMITE_LISTADO = 50
MAX_DETALLE_ERROR = 1024

# Estados de la tabla reconciliations (en inglés) con su etiqueta para la UI.
ETIQUETAS_ESTADO = {
    'pending': 'Pendiente',
    'uploaded': 'Enviada',
    'processing': 'En proceso',
    'reconciled': 'Conciliada',
    'error': 'Error',
}

_executor = ThreadPoolExecutor(
    max_workers=int(os.getenv('CONCILIACION_WORKERS', 2)),
    thread_name_prefix='conciliacion',
)
_lock_clientes = threading.Lock()
_cliente_s3 = None
SEGUNDOS_URL_DESCARGA = 300


class ConciliacionDuplicada(Exception):
    """La cartola ya fue enviada antes por el mismo tenant."""


class ConciliacionNoConfigurada(Exception):
    """Faltan las variables de entorno de S3 o Kafka."""


def _obtener_cliente_s3():
    global _cliente_s3
    if _cliente_s3 is None:
        with _lock_clientes:
            if _cliente_s3 is None:
                import boto3
                _cliente_s3 = boto3.client('s3', region_name=AWS_REGION, endpoint_url=S3_ENDPOINT_URL)
    return _cliente_s3


class ConciliacionService:
    """Solicitudes de conciliación de cartolas: registro en MySQL, PDF en S3 y aviso por Kafka."""

    @staticmethod
    def configurado() -> bool:
        return bool(S3_BUCKET and kafka_service.configurado())

    @staticmethod
    def validar_clave(clave: str) -> bool:
        """Compara en tiempo constante; sin clave configurada nadie puede subir."""
        if not CLAVE_MAESTRA or not clave:
            return False
        return hmac.compare_digest(str(clave).encode('utf-8'), CLAVE_MAESTRA.encode('utf-8'))

    @staticmethod
    def _resumen_resultado(resultado) -> str:
        """Texto corto con lo que reportó el conciliador en reconciliations.result."""
        if not resultado:
            return ''
        try:
            datos = json.loads(resultado) if isinstance(resultado, (str, bytes)) else resultado
            return f"{int(datos['conciliados'])} de {int(datos['movimientos'])} movimientos conciliados"
        except (ValueError, TypeError, KeyError):
            return ''

    @staticmethod
    def _formatear_fila(fila: dict) -> dict:
        def fecha(valor):
            return valor.strftime('%Y-%m-%d %H:%M') if isinstance(valor, datetime) else valor

        estado = fila.get('status') or 'pending'
        return {
            'id': fila['id'],
            'archivo': fila['original_filename'],
            'tamano_kb': round((fila.get('size_bytes') or 0) / 1024),
            'estado': estado,
            'estado_texto': ETIQUETAS_ESTADO.get(estado, estado),
            'detalle': fila.get('error_detail') or ConciliacionService._resumen_resultado(fila.get('result')),
            'solicitado_por': fila.get('requested_by') or '',
            'creado': fecha(fila.get('created_at')),
            'procesado': fecha(fila.get('processed_at')),
            'tiene_archivo': bool(fila.get('s3_key')),
        }

    def por_ids(self, tenant_uid: Any, ids) -> dict[int, dict]:
        """Archivo y fecha de las conciliaciones indicadas (solo del tenant), para el detalle de Trx."""
        ids = sorted({int(i) for i in ids if i})
        tenant_uid = ConfigurationService.normalize_tenant_uuid(tenant_uid)
        if not ids or not tenant_uid:
            return {}
        with get_db_connection(database=CONFIGURATION_DATABASE) as db:
            with db.cursor() as cursor:
                cursor.execute(
                    f"""
                    SELECT id, original_filename, processed_at
                    FROM reconciliations
                    WHERE tenant_uid = %s AND id IN ({', '.join(['%s'] * len(ids))})
                    """,
                    (tenant_uid, *ids),
                )
                filas = cursor.fetchall() or []
        return {
            fila['id']: {
                'id': fila['id'],
                'archivo': fila['original_filename'],
                'fecha': fila['processed_at'].isoformat() if isinstance(fila['processed_at'], datetime) else '',
            }
            for fila in filas
        }

    def obtener_pdf(self, tenant_uid: Any, id_conciliacion: int) -> tuple[str, bytes] | None:
        """(nombre, contenido) de la cartola para verla en la app; None si no existe o no es del tenant."""
        tenant_uid = ConfigurationService.normalize_tenant_uuid(tenant_uid)
        with get_db_connection(database=CONFIGURATION_DATABASE) as db:
            with db.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT original_filename, s3_bucket, s3_key FROM reconciliations
                    WHERE id = %s AND tenant_uid = %s
                    """,
                    (int(id_conciliacion), tenant_uid),
                )
                fila = cursor.fetchone()
        if not fila or not fila.get('s3_bucket') or not fila.get('s3_key'):
            return None
        respuesta = _obtener_cliente_s3().get_object(Bucket=fila['s3_bucket'], Key=fila['s3_key'])
        return fila['original_filename'] or 'cartola.pdf', respuesta['Body'].read()

    def url_descarga(self, tenant_uid: Any, id_conciliacion: int) -> str | None:
        """URL firmada (5 min) para descargar la cartola; None si no existe o no es del tenant."""
        tenant_uid = ConfigurationService.normalize_tenant_uuid(tenant_uid)
        with get_db_connection(database=CONFIGURATION_DATABASE) as db:
            with db.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT original_filename, s3_bucket, s3_key FROM reconciliations
                    WHERE id = %s AND tenant_uid = %s
                    """,
                    (int(id_conciliacion), tenant_uid),
                )
                fila = cursor.fetchone()
        if not fila or not fila.get('s3_bucket') or not fila.get('s3_key'):
            return None
        nombre = quote(fila['original_filename'] or 'cartola.pdf')
        return _obtener_cliente_s3().generate_presigned_url(
            'get_object',
            Params={
                'Bucket': fila['s3_bucket'],
                'Key': fila['s3_key'],
                'ResponseContentType': 'application/pdf',
                'ResponseContentDisposition': f"attachment; filename*=UTF-8''{nombre}",
            },
            ExpiresIn=SEGUNDOS_URL_DESCARGA,
        )

    def listar(self, tenant_uid: Any, limite: int = LIMITE_LISTADO) -> list[dict]:
        tenant_uid = ConfigurationService.normalize_tenant_uuid(tenant_uid)
        with get_db_connection(database=CONFIGURATION_DATABASE) as db:
            with db.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, original_filename, size_bytes, status, error_detail,
                           requested_by, created_at, processed_at, result, s3_key
                    FROM reconciliations
                    WHERE tenant_uid = %s
                    ORDER BY created_at DESC, id DESC
                    LIMIT %s
                    """,
                    (tenant_uid, int(limite)),
                )
                filas = cursor.fetchall() or []
        return [self._formatear_fila(fila) for fila in filas]

    def solicitar(self, tenant_uid: Any, nombre: str, contenido: bytes, usuario: str = '') -> dict:
        """Registra la solicitud y deja el envío a S3/Kafka en segundo plano."""
        if not self.configurado():
            raise ConciliacionNoConfigurada()
        tenant_uid = ConfigurationService.normalize_tenant_uuid(tenant_uid)
        sha256 = hashlib.sha256(contenido).hexdigest()
        nombre = os.path.basename(nombre or 'cartola.pdf')[:255]
        usuario = (usuario or '')[:255] or None

        with get_db_connection(database=CONFIGURATION_DATABASE) as db:
            with db.cursor() as cursor:
                cursor.execute(
                    "SELECT id, status FROM reconciliations WHERE tenant_uid = %s AND sha256 = %s",
                    (tenant_uid, sha256),
                )
                existente = cursor.fetchone()
                if existente and existente['status'] != 'error':
                    raise ConciliacionDuplicada()
                if existente:
                    # Un intento fallido se reutiliza para reintentar con el mismo archivo.
                    id_conciliacion = existente['id']
                    cursor.execute(
                        """
                        UPDATE reconciliations
                        SET status = 'pending', error_detail = NULL, original_filename = %s,
                            requested_by = %s, created_at = CURRENT_TIMESTAMP
                        WHERE id = %s
                        """,
                        (nombre, usuario, id_conciliacion),
                    )
                else:
                    cursor.execute(
                        """
                        INSERT INTO reconciliations
                            (tenant_uid, original_filename, sha256, size_bytes, status, requested_by)
                        VALUES (%s, %s, %s, %s, 'pending', %s)
                        """,
                        (tenant_uid, nombre, sha256, len(contenido), usuario),
                    )
                    id_conciliacion = cursor.lastrowid

        _executor.submit(self._procesar, id_conciliacion, tenant_uid, nombre, sha256, contenido, usuario)
        return {'id': id_conciliacion, 'estado': 'pending'}

    def _procesar(self, id_conciliacion: int, tenant_uid: str, nombre: str,
                  sha256: str, contenido: bytes, usuario: str | None) -> None:
        ahora = datetime.now(timezone.utc)
        s3_key = f"{S3_PREFIX}/{tenant_uid}/{ahora:%Y}/{ahora:%m}/{id_conciliacion}-{sha256[:12]}.pdf"
        try:
            _obtener_cliente_s3().put_object(
                Bucket=S3_BUCKET,
                Key=s3_key,
                Body=contenido,
                ContentType='application/pdf',
                ServerSideEncryption='AES256',
                Metadata={'tenant-uid': tenant_uid, 'sha256': sha256},
            )
            self._actualizar_estado(id_conciliacion, 'uploaded', s3_bucket=S3_BUCKET, s3_key=s3_key)

            mensaje = {
                'reconciliation_id': id_conciliacion,
                'tenant_uid': tenant_uid,
                'bucket': S3_BUCKET,
                'key': s3_key,
                'original_filename': nombre,
                'sha256': sha256,
                'requested_by': usuario,
                'requested_at': ahora.isoformat(),
            }
            topico = kafka_service.publicar(kafka_service.TIPO_CONCILIAR, tenant_uid, mensaje)
            self._actualizar_estado(id_conciliacion, 'processing')
            logger.info(f"Conciliación {id_conciliacion} enviada a {topico}")
        except Exception as error:
            logger.exception(f"No se pudo enviar la conciliación {id_conciliacion}")
            try:
                self._actualizar_estado(
                    id_conciliacion, 'error',
                    error_detail=f"{type(error).__name__}: {error}"[:MAX_DETALLE_ERROR],
                )
            except Exception:
                logger.exception(f"No se pudo marcar con error la conciliación {id_conciliacion}")

    @staticmethod
    def _actualizar_estado(id_conciliacion: int, status: str, **campos) -> None:
        permitidos = {'s3_bucket', 's3_key', 'error_detail'}
        columnas = [f"{columna} = %s" for columna in campos if columna in permitidos]
        valores = [campos[columna] for columna in campos if columna in permitidos]
        # El conciliador puede terminar antes que este hilo: nunca se pisa un estado final.
        sql = (f"UPDATE reconciliations SET {', '.join(['status = %s'] + columnas)} "
               "WHERE id = %s AND status <> 'reconciled'")
        with get_db_connection(database=CONFIGURATION_DATABASE) as db:
            with db.cursor() as cursor:
                cursor.execute(sql, tuple([status] + valores + [id_conciliacion]))
