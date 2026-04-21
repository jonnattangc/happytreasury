import logging
import os
import time
import pymysql.cursors
import psutil
from datetime import datetime

class PerfileService:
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

