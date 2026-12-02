import os

# Kafka: un tópico dedicado por tipo de procesamiento (<prefijo>.<tipo>), igual que la app web.
TIPO_PROCESAMIENTO = 'conciliar'
KAFKA_BOOTSTRAP_SERVERS = [s.strip() for s in os.getenv('KAFKA_BOOTSTRAP_SERVERS', '').split(',') if s.strip()]
KAFKA_TOPIC_PREFIX = os.getenv('KAFKA_TOPIC_PREFIX', 'happytreasury').strip().strip('.')
KAFKA_TOPIC = (os.getenv(f'KAFKA_TOPIC_{TIPO_PROCESAMIENTO.upper()}', '').strip()
               or f'{KAFKA_TOPIC_PREFIX}.{TIPO_PROCESAMIENTO}')
KAFKA_GROUP_ID = os.getenv('KAFKA_GROUP_ID_CONCILIADOR', 'conciliador').strip()
KAFKA_SECURITY_PROTOCOL = os.getenv('KAFKA_SECURITY_PROTOCOL', '').strip()
KAFKA_SASL_MECHANISM = os.getenv('KAFKA_SASL_MECHANISM', 'PLAIN')
KAFKA_SASL_USERNAME = os.getenv('KAFKA_SASL_USERNAME')
KAFKA_SASL_PASSWORD = os.getenv('KAFKA_SASL_PASSWORD')

# S3
AWS_REGION = os.getenv('AWS_REGION', '').strip() or None
S3_ENDPOINT_URL = os.getenv('S3_ENDPOINT_URL', '').strip() or None
MAX_PDF_BYTES = int(os.getenv('CONCILIACION_MAX_MB', 10)) * 1024 * 1024

# MySQL: reconciliations/accounts en happytreasury; Trx en SCHEMA_BD.
HOST_BD = os.getenv('HOST_BD', '')
PORT_BD = int(os.getenv('PORT_BD', 3306))
USER_BD = os.getenv('USER_BD', '')
PASS_BD = os.getenv('PASS_BD', '')
SCHEMA_CONFIGURACION = 'happytreasury'
SCHEMA_TRX = os.getenv('SCHEMA_BD', '').strip() or SCHEMA_CONFIGURACION
# Cliente de Trx por defecto si el tenant no tiene cuenta (mismo criterio que la app).
TRX_CLIENT_ID = os.getenv('TRX_CLIENT_ID', '2').strip()

# Matching estricto (cartolas con hora y RUT): monto + RUT + fecha/hora con tolerancia.
TOLERANCIA_MINUTOS = int(os.getenv('CONCILIACION_TOLERANCIA_MIN', 5))
# Cartolas sin hora/RUT (ej. Tenpo): monto + dirección + fecha (mismo día o hasta N días
# después, por transferencias nocturnas) + nombre igual (normalizado, ver normalizar_nombre).
DIAS_SIN_HORA = int(os.getenv('CONCILIACION_DIAS_SIN_HORA', 1))
# Si el nombre no es exactamente igual (normalizado), se acepta uno parecido con al menos
# este porcentaje de similitud (Levenshtein). 0.9 = 90 %.
SIMILITUD_NOMBRE_MIN = float(os.getenv('CONCILIACION_SIMILITUD_NOMBRE', 0.9))
# name_origen con que se registran las transferencias enviadas (cargos): el banco no informa
# el destinatario. El conciliador lo reemplaza por el nombre que trae la cartola.
NOMBRES_ENVIADA = tuple(
    n.strip().lower() for n in os.getenv('CONCILIACION_NOMBRE_ENVIADA', 'tenpo').split(',') if n.strip()
)
# Ganancia diaria (rentabilidad de la cuenta): una Trx por mes y cliente, creada o actualizada al
# procesar la cartola. Las de días anteriores al saldo de apertura (Trx tipo apertura) se omiten,
# porque ese saldo ya las incluye.
TIPO_TRX_GANANCIA = os.getenv('TRX_TIPO_GANANCIA', 'ganancia').strip()
TIPO_TRX_APERTURA = os.getenv('TRX_TIPO_APERTURA', 'apertura').strip()
NOMBRE_GANANCIA = os.getenv('CONCILIACION_NOMBRE_GANANCIA', 'Ganancia diaria').strip()
# Reintentos ante fallas transitorias (BD, S3) antes de marcar la solicitud con error.
MAX_INTENTOS = int(os.getenv('CONCILIACION_MAX_INTENTOS', 3))
LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO').upper()
