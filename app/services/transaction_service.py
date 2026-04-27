import logging
import math
import os
import time
import pymysql.cursors
import psutil
from datetime import datetime


class TransactionService:
    db = None

    def __init__(self):
        try:
            host: str = os.environ.get('HOST_BD')
            port: int = int(os.environ.get('PORT_BD', -1))
            user_bd: str = os.environ.get('USER_BD')
            pass_bd: str = os.environ.get('PASS_BD')
            eschema: str = os.environ.get('SCHEMA_BD')

            self.db = pymysql.connect(
                host=host, port=port, user=user_bd, password=pass_bd,
                database=eschema, cursorclass=pymysql.cursors.DictCursor,
            )
        except Exception as e:
            logging.error(f"ERROR BD: {e}")
            self.db = None

    def __del__(self):
        if self.db is not None:
            self.db.close()

    def get_transacciones(self, page: int = 1, per_page: int = 10, data = None) -> dict:
        offset = (page - 1) * per_page
        try:
            additional_data : str = ''
            if data is not None and 'client' in data:
                additional_data = f"WHERE client_id = '{data['client']['id']}'"
            sql = f"SELECT COUNT(*) AS total FROM Trx {additional_data}"
            #logging.info(f"SQL1: {sql}")
            cursor = self.db.cursor()
            cursor.execute(sql)
            total = cursor.fetchone()['total']
            sql = f"""SELECT amount, name_origen, rut_origen, bank_origin, date_trx FROM Trx {additional_data} ORDER BY id DESC LIMIT %s OFFSET %s"""
            #logging.info(f"SQL2: {sql}")
            cursor.execute(sql,(per_page, offset))
            rows = cursor.fetchall()
            cursor.close()
            total_paginas = max(1, math.ceil(total / per_page))
            return {'transactions': rows, 'total': total, 'pagina': page, 'por_pagina': per_page, 'total_paginas': total_paginas}
        except Exception as e:
            logging.error(f"ERROR get_transacciones: {e}")
            return {'transactions': [], 'total': 0, 'pagina': page, 'por_pagina': per_page, 'total_paginas': 1}
