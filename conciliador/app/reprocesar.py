"""Vuelve a procesar una conciliación ya registrada, con el log detallado por movimiento.

Uso (dentro del contenedor):
    docker exec conciliador-happytreasury python reprocesar.py <id_conciliacion>
    docker exec -e LOG_LEVEL=DEBUG conciliador-happytreasury python reprocesar.py <id_conciliacion>

Solo considera las Trx que siguen sin conciliar: las que ya concilió una pasada anterior no se
tocan (y sus movimientos aparecerán como no conciliados, con el motivo "ya estaba conciliada").

Solo la ganancia diaria (relleno de cartolas procesadas antes de que existiera), sin tocar la
conciliación ni su resultado:
    docker exec conciliador-happytreasury python reprocesar.py --solo-ganancias <id_conciliacion> [...]
"""
import logging
import sys

import config
from conciliacion import procesar, procesar_ganancias, SolicitudInvalida
from database import transaccion

logging.basicConfig(level=config.LOG_LEVEL, format='%(asctime)s %(levelname)s [%(name)s] %(message)s',
                    stream=sys.stdout)


def _mensaje(id_conciliacion: int) -> dict | None:
    with transaccion() as db, db.cursor() as cursor:
        cursor.execute(
            "SELECT id, tenant_uid, s3_bucket, s3_key, status FROM reconciliations WHERE id = %s",
            (id_conciliacion,),
        )
        fila = cursor.fetchone()
    if not fila or not fila['s3_key']:
        print(f'La conciliación {id_conciliacion} no existe o no tiene archivo en S3')
        return None
    return {'reconciliation_id': fila['id'], 'tenant_uid': fila['tenant_uid'],
            'bucket': fila['s3_bucket'], 'key': fila['s3_key']}


def main() -> int:
    argumentos = sys.argv[1:]
    solo_ganancias = bool(argumentos) and argumentos[0] == '--solo-ganancias'
    ids = argumentos[1:] if solo_ganancias else argumentos
    if not ids or not all(i.isdigit() for i in ids) or (not solo_ganancias and len(ids) != 1):
        print(__doc__)
        return 2
    codigo = 0
    for id_conciliacion in map(int, ids):
        mensaje = _mensaje(id_conciliacion)
        if mensaje is None:
            codigo = 1
            continue
        try:
            if solo_ganancias:
                for g in procesar_ganancias(mensaje):
                    print(f"Conciliación {id_conciliacion}: ganancia {g['periodo']} {g['accion']} "
                          f"${g['monto']:,} ({g['dias']} días)".replace(',', '.'))
            else:
                procesar(mensaje, forzar=True)
        except SolicitudInvalida as error:
            print(f'No se pudo reprocesar {id_conciliacion}: {error}')
            codigo = 1
    return codigo


if __name__ == '__main__':
    sys.exit(main())
