import logging
import math

from services.database import get_db_connection


class TransactionService:

    def get_transacciones(self, page: int = 1, per_page: int = 10, data=None) -> dict:
        offset = (page - 1) * per_page
        try:
            filtros = []
            parametros = []
            if data is not None and 'client' in data:
                client_id = data['client'].get('id') or data['client'].get('uuid')
                if client_id:
                    filtros.append("client_id = %s")
                    parametros.append(client_id)

            where_clause = f"WHERE {' AND '.join(filtros)}" if filtros else ""

            sql_count = f"SELECT COUNT(*) AS total FROM Trx {where_clause}"
            sql_data = (
                f"SELECT amount, name_origen, rut_origen, bank_origin, date_trx "
                f"FROM Trx {where_clause} ORDER BY date_trx DESC LIMIT %s OFFSET %s"
            )

            with get_db_connection() as db:
                with db.cursor() as cursor:
                    cursor.execute(sql_count, tuple(parametros))
                    total = cursor.fetchone()['total']
                    cursor.execute(sql_data, tuple(parametros + [per_page, offset]))
                    rows = cursor.fetchall()

            total_paginas = max(1, math.ceil(total / per_page))
            return {
                'transactions': rows,
                'total': total,
                'pagina': page,
                'por_pagina': per_page,
                'total_paginas': total_paginas,
            }
        except Exception as e:
            logging.error(f"ERROR get_transacciones: {e}")
            return {'transactions': [], 'total': 0, 'pagina': page, 'por_pagina': per_page, 'total_paginas': 1}
