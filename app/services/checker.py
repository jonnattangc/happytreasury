import logging
import os
import time
import pymysql.cursors
import psutil
from datetime import datetime

# from utils import Banks  # módulo 'utils' no existe — eliminado


class Checker:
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

    def is_connect(self) -> str:
        version = 'Desconocida'
        if self.db is not None:
            try:
                cursor = self.db.cursor()
                cursor.execute("SELECT VERSION() AS version")
                row = cursor.fetchone()
                version = row['version'] if row else version
                cursor.close()
                logging.info(f"BD Version: {version}")
            except Exception as e:
                logging.error(f"ERROR is_connect: {e}")
        return version

    def get_info(self) -> dict:
        m1 = time.time()
        logging.info("Check Status General")
        memoria = psutil.virtual_memory()
        disco = psutil.disk_usage('/')

        data = {
            'Memoria': {
                'Total': f"{memoria.total / (1024**3):.2f} GB",
                'Disponible': f"{memoria.available / (1024**3):.2f} GB",
                'Utilizada': f"{memoria.used / (1024**3):.2f} GB, {memoria.percent}%",
            },
            'Disco': {
                'Total': f"{disco.total / (1024**3):.2f} GB",
                'Disponible': f"{disco.free / (1024**3):.2f} GB",
                'Utilizada': f"{disco.used / (1024**3):.2f} GB, {disco.percent}%",
            },
            'CPU': {
                'Cores': psutil.cpu_count(logical=False),
                'Total': psutil.cpu_count(logical=True),
            },
            'Database': {
                'NAME': 'MySQL',
                'Version': self.is_connect(),
            },
            'Uptime': str(datetime.now() - datetime.fromtimestamp(psutil.boot_time())),
        }
        logging.info(f"Response in {time.time() - m1:.3f}s")
        return data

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
