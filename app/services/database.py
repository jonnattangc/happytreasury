import logging
import os
import queue
import threading
from contextlib import contextmanager
from typing import Optional

import pymysql
import pymysql.cursors


class DatabasePool:
    """Pool ligero de conexiones MySQL basado en pymysql."""

    _instance: Optional['DatabasePool'] = None
    _lock = threading.Lock()

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self, max_connections: int = 10):
        if self._initialized:
            return

        self.host: str = os.environ.get('HOST_BD', '')
        self.port: int = int(os.environ.get('PORT_BD', -1))
        self.user: str = os.environ.get('USER_BD', '')
        self.password: str = os.environ.get('PASS_BD', '')
        self.database: str = os.environ.get('SCHEMA_BD', '') or 'happytreasury'
        self.max_connections: int = max_connections

        self._pool: queue.Queue = queue.Queue(maxsize=max_connections)
        self._created: int = 0
        self._pool_lock = threading.Lock()
        self._initialized = True

    def _create_connection(self):
        """Crea una nueva conexión con pymysql."""
        return pymysql.connect(
            host=self.host,
            port=self.port,
            user=self.user,
            password=self.password,
            database=self.database,
            cursorclass=pymysql.cursors.DictCursor,
            autocommit=True,
        )

    def _get_conn(self):
        """Obtiene una conexión del pool o crea una nueva si hay capacidad."""
        try:
            return self._pool.get_nowait()
        except queue.Empty:
            with self._pool_lock:
                if self._created < self.max_connections:
                    self._created += 1
                    return self._create_connection()
            # Si se alcanzó el máximo, espera hasta que haya una disponible.
            return self._pool.get(timeout=5)

    def _release_conn(self, conn):
        """Devuelve una conexión al pool si está viva; si no, la cierra."""
        try:
            if conn.open:
                self._pool.put_nowait(conn)
                return
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass
        with self._pool_lock:
            self._created = max(0, self._created - 1)

    def close_all(self):
        """Cierra todas las conexiones del pool."""
        with self._pool_lock:
            while not self._pool.empty():
                try:
                    conn = self._pool.get_nowait()
                    conn.close()
                except Exception:
                    pass
            self._created = 0


@contextmanager
def get_db_connection(database: Optional[str] = None):
    """Entrega una conexión del pool o una conexión puntual a otro esquema MySQL."""
    default_database = DatabasePool().database
    if database and database != default_database:
        conn = None
        try:
            pool = DatabasePool()
            conn = pymysql.connect(
                host=pool.host,
                port=pool.port,
                user=pool.user,
                password=pool.password,
                database=database,
                cursorclass=pymysql.cursors.DictCursor,
                autocommit=True,
            )
            yield conn
        finally:
            if conn is not None:
                conn.close()
        return

    pool = DatabasePool()
    conn = None
    try:
        conn = pool._get_conn()
        yield conn
    except Exception as e:
        logging.error(f"ERROR obteniendo conexión BD: {e}")
        raise
    finally:
        if conn is not None:
            pool._release_conn(conn)
