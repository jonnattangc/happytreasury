import json
import logging
import math
import os
from datetime import date, datetime, timedelta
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
# Movimientos que no son transferencias pero sí suman al saldo de la cuenta: saldo de apertura
# (Liquibase) y ganancia diaria mensual (conciliador). No cuentan como "recibidas".
TIPO_APERTURA = 'apertura'
TIPO_GANANCIA = 'ganancia'
NOMBRE_TESORERO = 'Tesorero'
_SQL_TIPO = "LOWER(TRIM(COALESCE(trx_type, 'rx')))"
SQL_ES_ENVIADA = f"{_SQL_TIPO} IN ('enviada', 'tx')"
SQL_ES_RECIBIDA = f"{_SQL_TIPO} NOT IN ('enviada', 'tx', '{TIPO_APERTURA}', '{TIPO_GANANCIA}')"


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
            for direccion, condicion in (('rx', SQL_ES_RECIBIDA), ('tx', SQL_ES_ENVIADA)):
                if inicio is not None:
                    condicion = f"{condicion} AND date_trx >= %s"
                    limites += [inicio, inicio]
                columnas.append(f"COALESCE(SUM(CASE WHEN {condicion} THEN 1 ELSE 0 END), 0) AS {periodo}_{direccion}_cantidad")
                columnas.append(f"COALESCE(SUM(CASE WHEN {condicion} THEN amount END), 0) AS {periodo}_{direccion}_monto")
        # Ajustes del saldo (histórico): saldo de apertura y ganancia diaria.
        for tipo in (TIPO_APERTURA, TIPO_GANANCIA):
            columnas.append(f"COALESCE(SUM(CASE WHEN {_SQL_TIPO} = '{tipo}' THEN amount END), 0) AS ajuste_{tipo}")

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
                try:
                    ganancia_estimada = self._estimar_ganancia(cursor, where_cliente, parametros, ahora.date())
                except Exception as error:
                    logging.error(f"ERROR estimando ganancia: {error}")
                    ganancia_estimada = None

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
        resultado['apertura'] = int(resumen.get(f'ajuste_{TIPO_APERTURA}') or 0)
        resultado['ganancias'] = int(resumen.get(f'ajuste_{TIPO_GANANCIA}') or 0)
        # Saldo de la cuenta: apertura + lo recibido + ganancias - lo enviado (igual que el banco).
        resultado['saldo'] = (resultado['apertura'] + resultado['total']['monto'] + resultado['ganancias']
                              - resultado['enviadas']['monto'])
        resultado['ganancia_estimada'] = ganancia_estimada
        resultado['ultima'] = ultima
        resultado['ahora'] = ahora.isoformat()
        return resultado

    @staticmethod
    def simular_ganancia(saldo_inicial: int, tasa_diaria: float, movimientos_por_dia: dict,
                         desde: date, hasta: date) -> int:
        """Ganancia acumulada de desde a hasta (inclusive): cada día rinde tasa_diaria sobre el
        saldo del cierre del día anterior; luego se suman la ganancia y los movimientos del día."""
        saldo, total, dia = saldo_inicial, 0, desde
        while dia <= hasta:
            ganancia = round(saldo * tasa_diaria) if saldo > 0 else 0
            total += ganancia
            saldo += ganancia + int(movimientos_por_dia.get(dia, 0))
            dia += timedelta(days=1)
        return total

    def _estimar_ganancia(self, cursor, where_cliente: str, parametros: list, hoy: date) -> dict | None:
        """Ganancia diaria aún no conciliada: desde el día siguiente a la última ganancia de cartola
        hasta hoy, con la tasa implícita de ese último día. None si no hay ganancias conciliadas."""
        cursor.execute(
            f"SELECT amount, metadata FROM Trx {self._con_condicion(where_cliente, f'{_SQL_TIPO} = %s')} "
            "ORDER BY date_trx DESC, id DESC LIMIT 1",
            tuple(parametros + [TIPO_GANANCIA]),
        )
        fila = cursor.fetchone()
        dias = {}
        if fila:
            metadata = fila.get('metadata')
            try:
                metadata = json.loads(metadata) if isinstance(metadata, (str, bytes)) else metadata
            except ValueError:
                metadata = None
            dias = (metadata or {}).get('dias') or {}
        if not dias:
            return None
        ultimo_dia = max(dias)
        ganancia_ultimo_dia = int(dias[ultimo_dia])
        ultimo = date.fromisoformat(ultimo_dia)
        if ultimo >= hoy:
            return None

        # Saldo al cierre del día anterior al último: todo lo previo a ese día, más la ganancia de los
        # días anteriores del mismo mes (la Trx mensual está fechada al final del mes).
        signo = f"CASE WHEN {SQL_ES_ENVIADA} THEN -amount ELSE amount END"
        inicio_ultimo = datetime.combine(ultimo, datetime.min.time())
        cursor.execute(
            f"SELECT COALESCE(SUM({signo}), 0) AS saldo FROM Trx "
            f"{self._con_condicion(where_cliente, 'date_trx < %s')}",
            tuple(parametros + [inicio_ultimo]),
        )
        saldo_previo = int((cursor.fetchone() or {}).get('saldo') or 0) + int(fila['amount'] or 0) - ganancia_ultimo_dia
        if saldo_previo <= 0 or ganancia_ultimo_dia <= 0:
            return None
        tasa = ganancia_ultimo_dia / saldo_previo

        # Saldo al cierre del último día y movimientos posteriores, por día.
        fin_ultimo = inicio_ultimo + timedelta(days=1)
        cursor.execute(
            f"SELECT COALESCE(SUM({signo}), 0) AS saldo FROM Trx "
            f"{self._con_condicion(where_cliente, 'date_trx < %s')}",
            tuple(parametros + [fin_ultimo]),
        )
        saldo_cierre = int((cursor.fetchone() or {}).get('saldo') or 0)
        cursor.execute(
            f"SELECT DATE(date_trx) AS dia, COALESCE(SUM({signo}), 0) AS neto FROM Trx "
            f"{self._con_condicion(where_cliente, 'date_trx >= %s')} GROUP BY DATE(date_trx)",
            tuple(parametros + [fin_ultimo]),
        )
        movimientos = {f['dia']: int(f['neto'] or 0) for f in cursor.fetchall() if f.get('dia')}

        desde = ultimo + timedelta(days=1)
        monto = self.simular_ganancia(saldo_cierre, tasa, movimientos, desde, hoy)
        return {
            'monto': monto,
            'desde': desde.isoformat(),
            'hasta': hoy.isoformat(),
            'dias': (hoy - desde).days + 1,
            'tasa_diaria': tasa,
            'ultimo_conciliado': ultimo_dia,
        }
