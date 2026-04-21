import logging
import os
import time
import pymysql.cursors
import psutil
from datetime import datetime

# from utils import Banks  # módulo 'utils' no existe — eliminado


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

    def get_transacciones(self, page: int = 1, per_page: int = 10) -> dict:
        offset = (page - 1) * per_page
        try:
            cursor = self.db.cursor()
            cursor.execute("SELECT COUNT(*) AS total FROM Trx")
            total = cursor.fetchone()['total']
            cursor.execute(
                "SELECT * FROM Trx ORDER BY id DESC LIMIT %s OFFSET %s",
                (per_page, offset)
            )
            rows = cursor.fetchall()
            cursor.close()
            return {'transacciones': rows, 'total': total, 'pagina': page, 'por_pagina': per_page}
        except Exception as e:
            logging.error(f"ERROR get_transacciones: {e}")
            return {'transacciones': [], 'total': 0, 'pagina': page, 'por_pagina': per_page}
