import logging
import time
import psutil
from datetime import datetime

from services.database import get_db_connection


class Checker:

    def is_connect(self) -> str:
        version = 'Desconocida'
        try:
            with get_db_connection() as db:
                with db.cursor() as cursor:
                    cursor.execute("SELECT VERSION() AS version")
                    row = cursor.fetchone()
                    version = row['version'] if row else version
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
            with get_db_connection() as db:
                with db.cursor() as cursor:
                    cursor.execute("SELECT COUNT(*) AS total FROM Trx")
                    total = cursor.fetchone()['total']
                    cursor.execute(
                        "SELECT * FROM Trx ORDER BY date_trx DESC LIMIT %s OFFSET %s",
                        (per_page, offset)
                    )
                    rows = cursor.fetchall()
            return {'transacciones': rows, 'total': total, 'pagina': page, 'por_pagina': per_page}
        except Exception as e:
            logging.error(f"ERROR get_transacciones: {e}")
            return {'transacciones': [], 'total': 0, 'pagina': page, 'por_pagina': per_page}
