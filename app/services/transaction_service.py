import json
import logging
import math
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from services.account_service import AccountService
from services.configuration_service import ConfigurationService
from services.conciliation_service import ConciliacionService
from services.database import get_db_connection

# date_trx se registra en hora local del negocio, no en UTC.
ZONA_HORARIA_TRX = ZoneInfo(os.getenv('TIMEZONE_TRX', 'America/Santiago'))
# Cliente de Trx por defecto cuando el tenant no tiene cuenta registrada.
TRX_CLIENT_ID = os.getenv('TRX_CLIENT_ID', '2').strip()
# Valores de Trx.trx_type que identifican una transferencia saliente; el resto
# (rx, recibida o vacío) se considera recibida.
TIPOS_SALIENTES = ('enviada', 'tx')
NOMBRE_TESORERO = 'Tesorero'
SQL_ES_RECIBIDA = "LOWER(TRIM(COALESCE(trx_type, 'rx'))) NOT IN ('enviada', 'tx')"


class TransactionService:

    @staticmethod
    def _filtro_cliente(data) -> tuple[str, list]:
        """Construye el WHERE que limita las transacciones al cliente del tenant
        (tabla accounts); como respaldo usa TRX_CLIENT_ID y luego el de la sesión."""
        cuenta = AccountService().get_from_auth(data)
        if cuenta and cuenta.get('client_id'):
            return "WHERE client_id = %s", [cuenta['client_id']]
        if TRX_CLIENT_ID:
            return "WHERE client_id = %s", [TRX_CLIENT_ID]
        if data is not None and 'client' in data:
            client_id = data['client'].get('id') or data['client'].get('uuid')
            if client_id:
                return "WHERE client_id = %s", [client_id]
        return "", []

    @staticmethod
    def _con_condicion(where_clause: str, condicion: str) -> str:
        return f"{where_clause} AND {condicion}" if where_clause else f"WHERE {condicion}"

    @staticmethod
    def _normalizar_rut(rut: str) -> str:
        """Limpia un RUT de puntos y guiones para comparaciones de búsqueda."""
        return rut.replace('.', '').replace('-', '').lower().strip()

    @staticmethod
    def _serializar_fila_raw(row: dict) -> str:
        """Genera una representación JSON serializable de la fila para el modal."""
        copia = dict(row)
        fecha = copia.get('date_trx')
        if isinstance(fecha, datetime):
            copia['date_trx'] = fecha.isoformat()
        try:
            return json.dumps(copia, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            return '{}'

    @staticmethod
    def _normalizar_movimiento(row: dict) -> dict:
        """Agrega la dirección del movimiento; en las salientes el depositante es el Tesorero.
        Preserva el nombre original y adjunta una copia JSON para el detalle."""
        tipo = str(row.get('trx_type') or 'rx').strip().lower()
        row['es_saliente'] = tipo in TIPOS_SALIENTES
        if row['es_saliente']:
            row['name_origen_raw'] = row.get('name_origen')
            row['name_origen'] = NOMBRE_TESORERO

        row['_raw_json'] = TransactionService._serializar_fila_raw(row)
        return row

    @staticmethod
    def _agregar_conciliacion(rows: list[dict], data) -> None:
        """Agrega a cada fila 'conciliacion' (id, archivo, fecha) si fue conciliada contra una cartola."""
        ids = {row.get('reconciliation_id') for row in rows if row.get('reconciliation_id')}
        conciliaciones = {}
        if ids:
            try:
                tenant_uuid = ConfigurationService.tenant_uid_from_auth(data)
                conciliaciones = ConciliacionService().por_ids(tenant_uuid, ids)
            except Exception as e:
                logging.error(f"ERROR al cargar conciliaciones de Trx: {e}")
        for row in rows:
            row['conciliacion'] = conciliaciones.get(row.get('reconciliation_id'))

    def get_transacciones(
        self,
        page: int = 1,
        per_page: int = 10,
        data=None,
        search: str = None,
        tipo: str = None,
    ) -> dict:
        per_page = max(20, min(int(per_page), 100))
        offset = (page - 1) * per_page
        try:
            where_clause, parametros = self._filtro_cliente(data)

            if search:
                search_clean = search.strip().lower()
                rut_clean = self._normalizar_rut(search_clean)
                condicion = (
                    "(LOWER(TRIM(COALESCE(name_origen, ''))) LIKE %s "
                    "OR REPLACE(REPLACE(COALESCE(rut_origen, ''), '.', ''), '-', '') LIKE %s)"
                )
                where_clause = self._con_condicion(where_clause, condicion)
                parametros.extend([f"%{search_clean}%", f"%{rut_clean}%"])

            if tipo:
                tipo_lower = str(tipo).strip().lower()
                if tipo_lower == 'enviada':
                    where_clause = self._con_condicion(
                        where_clause,
                        "LOWER(TRIM(COALESCE(trx_type, 'rx'))) IN ('enviada', 'tx')",
                    )
                elif tipo_lower == 'recibida':
                    where_clause = self._con_condicion(
                        where_clause,
                        "LOWER(TRIM(COALESCE(trx_type, 'rx'))) NOT IN ('enviada', 'tx')",
                    )

            sql_count = f"SELECT COUNT(*) AS total FROM Trx {where_clause}"
            sql_data = (
                f"SELECT * FROM Trx {where_clause} ORDER BY date_trx DESC LIMIT %s OFFSET %s"
            )

            with get_db_connection() as db:
                with db.cursor() as cursor:
                    cursor.execute(sql_count, tuple(parametros))
                    total = cursor.fetchone()['total']
                    cursor.execute(sql_data, tuple(parametros + [per_page, offset]))
                    rows = cursor.fetchall()

            self._agregar_conciliacion(rows, data)
            total_paginas = max(1, math.ceil(total / per_page))
            return {
                'transactions': [self._normalizar_movimiento(row) for row in rows],
                'total': total,
                'pagina': page,
                'por_pagina': per_page,
                'total_paginas': total_paginas,
            }
        except Exception as e:
            logging.error(f"ERROR get_transacciones: {e}")
            return {'transactions': [], 'total': 0, 'pagina': page, 'por_pagina': per_page, 'total_paginas': 1}

    def get_resumen(self, data=None) -> dict:
        """Totales de transferencias recibidas y enviadas: histórico, hoy,
        últimos 7 y 30 días, más la última recibida."""
        where_cliente, parametros = self._filtro_cliente(data)
        where_recibidas = self._con_condicion(where_cliente, SQL_ES_RECIBIDA)
        ahora = datetime.now(ZONA_HORARIA_TRX).replace(tzinfo=None)
        desde = {
            'total': None,
            'hoy': ahora.replace(hour=0, minute=0, second=0, microsecond=0),
            'semana': ahora - timedelta(days=7),
            'mes': ahora - timedelta(days=30),
        }

        # Una columna de cantidad y otra de monto por cada (período, dirección).
        columnas, limites = [], []
        for periodo, inicio in desde.items():
            for direccion, condicion in (('rx', SQL_ES_RECIBIDA), ('tx', f"NOT ({SQL_ES_RECIBIDA})")):
                if inicio is not None:
                    condicion = f"{condicion} AND date_trx >= %s"
                    limites += [inicio, inicio]
                columnas.append(f"COALESCE(SUM(CASE WHEN {condicion} THEN 1 ELSE 0 END), 0) AS {periodo}_{direccion}_cantidad")
                columnas.append(f"COALESCE(SUM(CASE WHEN {condicion} THEN amount END), 0) AS {periodo}_{direccion}_monto")

        sql_resumen = f"SELECT {', '.join(columnas)} FROM Trx {where_cliente}"
        sql_ultima = (
            "SELECT amount, name_origen, bank_origin, date_trx "
            f"FROM Trx {where_recibidas} ORDER BY date_trx DESC, id DESC LIMIT 1"
        )

        with get_db_connection() as db:
            with db.cursor() as cursor:
                cursor.execute(sql_resumen, tuple(limites + parametros))
                resumen = cursor.fetchone() or {}
                cursor.execute(sql_ultima, tuple(parametros))
                ultima = cursor.fetchone()

        def totales(periodo: str, direccion: str) -> dict:
            return {
                'cantidad': int(resumen.get(f'{periodo}_{direccion}_cantidad') or 0),
                'monto': int(resumen.get(f'{periodo}_{direccion}_monto') or 0),
            }

        if ultima:
            fecha = ultima.get('date_trx')
            ultima = {
                'monto': int(ultima.get('amount') or 0),
                'origen': ultima.get('name_origen') or '',
                'banco': ultima.get('bank_origin') or '',
                'fecha': fecha.isoformat() if isinstance(fecha, datetime) else fecha,
            }

        # Cada período entrega las recibidas en la raíz y las enviadas en 'enviadas'.
        resultado = {
            periodo: {**totales(periodo, 'rx'), 'enviadas': totales(periodo, 'tx')}
            for periodo in desde
        }
        resultado['enviadas'] = resultado['total']['enviadas']
        # Total del curso: lo recibido menos lo enviado.
        resultado['saldo'] = resultado['total']['monto'] - resultado['enviadas']['monto']
        resultado['ultima'] = ultima
        resultado['ahora'] = ahora.isoformat()
        return resultado
