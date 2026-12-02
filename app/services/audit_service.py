import json
import logging
import math
import os

from services.apoderado_service import ApoderadoService
from services.configuration_service import CONFIGURATION_DATABASE
from services.database import get_db_connection

# RUTs (separados por coma) que pueden ver la página de auditoría.
AUDITORIA_RUTS: set = {
    rut.strip().upper()
    for rut in os.getenv('AUDITORIA_RUTS', '15.173.808-7').split(',')
    if rut.strip()
}

TAMANOS_PAGINA: tuple = (10, 20, 50, 100)
TAMANO_PAGINA_DEFECTO: int = 10

TIPOS_EVENTO: dict = {
    'login': 'Ingreso',
    'login_failed': 'Ingreso fallido',
    'logout': 'Salida',
    'navigation': 'Navegación',
    'action': 'Acción',
}

PAGINAS: dict = {
    'welcome': 'Bienvenida',
    'transactions': 'Movimientos',
    'messages': 'Avisos',
    'stats': 'Planilla',
    'chat': 'Chat',
    'settings': 'Ajustes',
    'profile': 'Perfil',
    'auditoria': 'Auditoría',
}

# (endpoint, método) -> descripción de la acción auditada.
ACCIONES: dict = {
    ('main.save_configuration', 'PUT'): 'Guardar configuración',
    ('main.mark_all_notices_as_read', 'PUT'): 'Marcar todos los avisos como leídos',
    ('main.mark_notice_as_read', 'PUT'): 'Marcar aviso como leído',
    ('main.chat', 'POST'): 'Pregunta al chat',
    ('main.solicitar_conciliacion', 'POST'): 'Solicitar conciliación',
    ('main.descargar_cartola', 'GET'): 'Descargar cartola',
    ('main.ver_cartola', 'GET'): 'Ver cartola',
    ('main.intranet_page', 'POST'): 'Sincronizar sesión',
}

# Eventos que ocurren solo en el navegador (POST /auditoria/evento):
# evento -> (descripción, campos de detalle permitidos). Lo demás se descarta.
EVENTOS_CLIENTE: dict = {
    'ver_movimiento': (
        'Ver detalle de movimiento',
        ('tipo', 'nombre', 'monto', 'fecha', 'md5sum', 'conciliacion'),
    ),
    'copiar_cuenta': ('Copiar datos de la cuenta', ('resultado',)),
    'ver_avisos': ('Ver avisos no leídos', ('no_leidos',)),
}

MAX_TEXTO_DETALLE: int = 500
MAX_VALOR_EVENTO: int = 255


def _ip_cliente(request) -> str:
    ip = (
        request.headers.get('CF-Connecting-IP')
        or (request.headers.get('X-Forwarded-For') or '').split(',')[0].strip()
        or request.remote_addr
        or ''
    )
    return ip[:64]


class AuditoriaService:
    """Registro y consulta de la tabla audit_log (esquema happytreasury)."""

    @staticmethod
    def es_auditor(apoderado: dict | None) -> bool:
        return bool(apoderado) and str(apoderado.get('rut', '')).upper() in AUDITORIA_RUTS

    @staticmethod
    def registrar(request, tipo: str, descripcion: str, apoderado: dict | None = None,
                  rut: str | None = None, detalle: dict | None = None,
                  http_status: int | None = None) -> None:
        """Inserta un evento; nunca interrumpe la petición si falla."""
        apoderado = apoderado or {}
        try:
            with get_db_connection(database=CONFIGURATION_DATABASE) as db:
                with db.cursor() as cursor:
                    cursor.execute(
                        """
                        INSERT INTO audit_log
                            (event_type, rut, user_name, description, detail, http_status, ip, user_agent)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            tipo,
                            (rut or apoderado.get('rut') or None),
                            (apoderado.get('nombre') or None),
                            descripcion[:255],
                            json.dumps(detalle, ensure_ascii=False) if detalle else None,
                            http_status,
                            _ip_cliente(request),
                            (request.headers.get('User-Agent') or '')[:512],
                        ),
                    )
        except Exception as error:
            logging.error(f"ERROR registrando auditoría: {error}")

    @classmethod
    def registrar_desde_respuesta(cls, request, response) -> None:
        """Hook after_request: registra navegación de páginas y acciones del sistema."""
        endpoint = request.endpoint or ''
        args = request.view_args or {}
        if endpoint == 'main.get_content':
            pagina = str(args.get('page_name', ''))
            detalle = {
                clave: request.args.get(clave)
                for clave in ('page', 'per_page', 'search', 'tipo')
                if request.args.get(clave)
            }
            cls.registrar(
                request, 'navigation', PAGINAS.get(pagina, pagina),
                apoderado=ApoderadoService.desde_request(request),
                detalle=detalle or None, http_status=response.status_code,
            )
            return

        descripcion = ACCIONES.get((endpoint, request.method))
        if not descripcion:
            return
        detalle = {clave: valor for clave, valor in args.items()}
        if endpoint == 'main.chat':
            pregunta = str((request.get_json(silent=True) or {}).get('question', '')).strip()
            detalle['pregunta'] = pregunta[:MAX_TEXTO_DETALLE]
        elif endpoint == 'main.solicitar_conciliacion':
            archivo = next(iter(request.files.values()), None)
            if archivo is not None:
                detalle['archivo'] = str(archivo.filename or '')[:255]
        cls.registrar(
            request, 'action', descripcion,
            apoderado=ApoderadoService.desde_request(request),
            detalle=detalle or None, http_status=response.status_code,
        )

    @classmethod
    def registrar_evento_cliente(cls, request, evento: str, detalle) -> bool:
        """Registra un evento del navegador si está en EVENTOS_CLIENTE; False si no se reconoce."""
        definicion = EVENTOS_CLIENTE.get(str(evento or ''))
        if not definicion:
            return False
        descripcion, campos = definicion
        detalle = detalle if isinstance(detalle, dict) else {}
        limpio = {
            campo: str(detalle[campo])[:MAX_VALOR_EVENTO]
            for campo in campos
            if detalle.get(campo) not in (None, '')
        }
        cls.registrar(
            request, 'action', descripcion,
            apoderado=ApoderadoService.desde_request(request),
            detalle=limpio or None, http_status=200,
        )
        return True

    @staticmethod
    def normalizar_tamano(por_pagina) -> int:
        try:
            por_pagina = int(por_pagina)
        except (TypeError, ValueError):
            return TAMANO_PAGINA_DEFECTO
        return por_pagina if por_pagina in TAMANOS_PAGINA else TAMANO_PAGINA_DEFECTO

    @staticmethod
    def _detalle_texto(detalle) -> str:
        if not detalle:
            return ''
        if isinstance(detalle, (str, bytes)):
            try:
                detalle = json.loads(detalle)
            except ValueError:
                return str(detalle)
        if isinstance(detalle, dict):
            return ' · '.join(f"{clave}: {valor}" for clave, valor in detalle.items())
        return str(detalle)

    def listar(self, pagina: int = 1, por_pagina: int = TAMANO_PAGINA_DEFECTO) -> dict:
        """Página de eventos, del más reciente al más antiguo."""
        por_pagina = self.normalizar_tamano(por_pagina)
        with get_db_connection(database=CONFIGURATION_DATABASE) as db:
            with db.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS total FROM audit_log")
                total = int(cursor.fetchone()['total'])
                total_paginas = max(1, math.ceil(total / por_pagina))
                pagina = min(max(1, int(pagina or 1)), total_paginas)
                cursor.execute(
                    """
                    SELECT id, created_at, event_type, rut, user_name, description, detail,
                           http_status, ip
                    FROM audit_log
                    ORDER BY created_at DESC, id DESC
                    LIMIT %s OFFSET %s
                    """,
                    (por_pagina, (pagina - 1) * por_pagina),
                )
                filas = cursor.fetchall()
        registros = []
        for fila in filas:
            fila['tipo_texto'] = TIPOS_EVENTO.get(fila['event_type'], fila['event_type'])
            fila['detalle_texto'] = self._detalle_texto(fila.get('detail'))
            registros.append(fila)
        return {
            'registros': registros,
            'pagina': pagina,
            'por_pagina': por_pagina,
            'total': total,
            'total_paginas': total_paginas,
        }
