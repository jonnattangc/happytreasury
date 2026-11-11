from contextlib import contextmanager

import pymysql
import pymysql.cursors

import config


def citar(nombre: str) -> str:
    """Cita un identificador MySQL (el esquema puede tener guiones)."""
    return '`' + nombre.replace('`', '``') + '`'


@contextmanager
def transaccion():
    """Conexión con transacción explícita: commit al salir bien, rollback si falla."""
    conn = pymysql.connect(
        host=config.HOST_BD,
        port=config.PORT_BD,
        user=config.USER_BD,
        password=config.PASS_BD,
        database=config.SCHEMA_CONFIGURACION,
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
        connect_timeout=10,
    )
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
