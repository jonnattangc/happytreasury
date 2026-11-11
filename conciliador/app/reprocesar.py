"""Vuelve a procesar una conciliación ya registrada, con el log detallado por movimiento.

Uso (dentro del contenedor):
    docker exec conciliador-happytreasury python reprocesar.py <id_conciliacion>
    docker exec -e LOG_LEVEL=DEBUG conciliador-happytreasury python reprocesar.py <id_conciliacion>

Solo considera las Trx que siguen sin conciliar: las que ya concilió una pasada anterior no se
tocan (y sus movimientos aparecerán como no conciliados, con el motivo "ya estaba conciliada").
"""
import logging
import sys

import config
from conciliacion import procesar, SolicitudInvalida
from database import transaccion

logging.basicConfig(level=config.LOG_LEVEL, format='%(asctime)s %(levelname)s [%(name)s] %(message)s',
                    stream=sys.stdout)


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        print(__doc__)
        return 2
    id_conciliacion = int(sys.argv[1])
    with transaccion() as db, db.cursor() as cursor:
        cursor.execute(
            "SELECT id, tenant_uid, s3_bucket, s3_key, status FROM reconciliations WHERE id = %s",
            (id_conciliacion,),
        )
        fila = cursor.fetchone()
    if not fila or not fila['s3_key']:
        print(f'La conciliación {id_conciliacion} no existe o no tiene archivo en S3')
        return 1
    mensaje = {'reconciliation_id': fila['id'], 'tenant_uid': fila['tenant_uid'],
               'bucket': fila['s3_bucket'], 'key': fila['s3_key']}
    try:
        procesar(mensaje, forzar=True)
    except SolicitudInvalida as error:
        print(f'No se pudo reprocesar: {error}')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
