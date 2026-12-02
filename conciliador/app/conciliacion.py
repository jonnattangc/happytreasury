"""Conciliación de una cartola: movimientos del PDF contra Trx del tenant.

Reglas de Trx:
- Cada Trx se identifica por md5sum (único por movimiento).
- trx_type define si es recibida (abono) o enviada (cargo), igual que en el resto de los procesos.
- name_origen nunca está vacío. En las enviadas vale "Tenpo" porque el banco no informa el
  destinatario; en las recibidas es el nombre de quien depositó.
- date_trx es el momento en que se procesó la operación y es lo que manda para ordenar.

Criterios, según lo que traiga la cartola (siempre deben coincidir monto y dirección):
- monto_rut_hora: cartola con hora y RUT. RUT igual y fecha/hora dentro de la tolerancia (±5 min).
- monto_fecha_nombre: abono en cartola sin hora/RUT (ej. Tenpo). Trx del mismo día o hasta N
  días después y name_origen igual a la contraparte de la cartola, comparando ambos en minúsculas,
  sin espacios y sin caracteres raros (normalizar_nombre).
- monto_fecha_nombre_aprox: como el anterior, pero sin nombre exacto: se acepta uno con similitud
  Levenshtein >= CONCILIACION_SIMILITUD_NOMBRE (90 %). Un nombre exacto siempre tiene prioridad.
- monto_fecha: cargo en cartola sin hora/RUT. La Trx tiene name_origen "Tenpo", así que no hay
  nombre que comparar; al conciliar se completa name_origen con el destinatario de la cartola.

Desempate: cada Trx se usa una sola vez; gana el criterio estricto, luego la menor diferencia de
días. Si aun así hay varias Trx igual de válidas (ej. cargos del
mismo monto el mismo día, sin nombre que los distinga), se asignan por date_trx: se recorren de
la más temprana a la más tardía. El orden en que el banco lista el PDF no se usa.

Ganancia diaria: no se concilia. Se suma por mes en una Trx (trx_type TIPO_TRX_GANANCIA, ya
conciliada) identificada por md5('ganancia:<client_id>:<aaaa-mm>'); el detalle por día queda en
metadata.dias, así reprocesar o cargar dos cartolas del mismo mes no duplica montos.
"""
import hashlib
import json
import logging
import re
from datetime import date, datetime, timedelta

import config
from almacenamiento import descargar_pdf
from database import transaccion, citar
from parsers import extraer_movimientos
from parsers.generico import normalizar_rut
from parsers.modelo import Movimiento, ABONO, CARGO, GANANCIA

logger = logging.getLogger('CONCILIACION')

TIPOS_SALIENTES = ('enviada', 'tx')

CRITERIO_ESTRICTO = 'monto_rut_hora'
CRITERIO_NOMBRE = 'monto_fecha_nombre'
CRITERIO_NOMBRE_APROX = 'monto_fecha_nombre_aprox'
CRITERIO_ENVIADA = 'monto_fecha'
MAX_DETALLE_RESULTADO = 500
MAX_DETALLE_ERROR = 1024


class SolicitudInvalida(Exception):
    """Error permanente: reintentar no lo resuelve."""


def es_enviada(trx: dict) -> bool:
    """trx_type identifica la dirección (mismo criterio que la app: 'enviada'/'tx' = cargo)."""
    return str(trx.get('trx_type') or 'rx').strip().lower() in TIPOS_SALIENTES


def nombre_pendiente(trx: dict, nombres_enviada: tuple[str, ...]) -> bool:
    """name_origen todavía tiene el valor del banco (ej. 'Tenpo') y no el destinatario."""
    return str(trx.get('name_origen') or '').strip().lower() in nombres_enviada


def _ruts_trx(trx: dict) -> set[str]:
    candidatos = (trx.get('rut_origen'), trx.get('rut_destino'))
    return {rut for rut in (normalizar_rut(str(c)) for c in candidatos if c) if rut}


def normalizar_nombre(nombre: str | None) -> str:
    """Minúsculas, sin espacios y sin caracteres raros (todo lo que no sea a-z o 0-9).

    Se borran (no se convierten) las tildes y la ñ, igual en ambos lados: así 'María Gabriela'
    de la cartola y 'Mar\ufffdA Gabriela' de la BD quedan ambos 'maragabriela', y
    'Enrique Andres Garay Cabezas' calza con 'Enrique Andresgaraycabezas'.
    """
    return re.sub(r'[^a-z0-9]', '', str(nombre or '').lower())


def _distancia_levenshtein(a: str, b: str) -> int:
    """Cantidad mínima de letras a cambiar, agregar o quitar para pasar de a a b."""
    if len(a) < len(b):
        a, b = b, a
    anterior = list(range(len(b) + 1))
    for i, letra_a in enumerate(a, start=1):
        actual = [i]
        for j, letra_b in enumerate(b, start=1):
            actual.append(min(anterior[j] + 1, actual[j - 1] + 1, anterior[j - 1] + (letra_a != letra_b)))
        anterior = actual
    return anterior[-1]


def similitud_nombre(nombre_cartola: str | None, nombre_trx: str | None) -> float:
    """Similitud entre 0 y 1 de los nombres normalizados (normalizar_nombre).

    1.0 si son iguales; si no, 1 - distancia de Levenshtein / largo del más largo. Ej.:
    'rosaliadelourdesherreragarcia' vs 'rosaliadelourdeherreragarcia' (falta una letra) = 0.97,
    'anaperezsoto' vs 'juanaperezsoto' = 0.86.
    """
    a, b = normalizar_nombre(nombre_cartola), normalizar_nombre(nombre_trx)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return 1 - _distancia_levenshtein(a, b) / max(len(a), len(b))


def motivo_no_conciliable(movimiento: Movimiento) -> str | None:
    if (movimiento.tiene_hora and movimiento.rut) or movimiento.contraparte:
        return None
    if not movimiento.tiene_hora:
        return 'sin_hora'
    return 'sin_rut'


def _evaluar(movimiento: Movimiento, trx: dict, tolerancia: timedelta, dias_sin_hora: int,
             similitud_min: float, nombres_enviada: tuple[str, ...]) -> tuple | None:
    """(prioridad, diferencia, -similitud, criterio, similitud) si la Trx es candidata."""
    fecha_trx = trx.get('date_trx')
    if not isinstance(fecha_trx, datetime) or not trx.get('md5sum'):
        return None
    if int(trx.get('amount') or 0) != movimiento.monto:
        return None
    enviada = es_enviada(trx)
    if movimiento.tipo and movimiento.tipo != (CARGO if enviada else ABONO):
        return None

    if movimiento.tiene_hora and movimiento.rut:
        if movimiento.rut not in _ruts_trx(trx):
            return None
        diferencia = abs(fecha_trx - movimiento.fecha)
        if diferencia > tolerancia:
            return None
        return (0, int(diferencia.total_seconds()), 0.0, CRITERIO_ESTRICTO, None)

    if not movimiento.contraparte:
        return None
    dias = (fecha_trx.date() - movimiento.fecha.date()).days
    if not 0 <= dias <= dias_sin_hora:
        return None
    if enviada and nombre_pendiente(trx, nombres_enviada):
        # El banco no informa el destinatario: no hay nombre que comparar.
        return (1, dias * 86400, 0.0, CRITERIO_ENVIADA, None)
    similitud = similitud_nombre(movimiento.contraparte, trx.get('name_origen'))
    if similitud == 1.0:
        return (1, dias * 86400, -similitud, CRITERIO_NOMBRE, 1.0)
    if similitud >= similitud_min:
        # Nombre parecido: solo se usa si ningún movimiento la toma con nombre exacto (prioridad 2).
        return (2, dias * 86400, -similitud, CRITERIO_NOMBRE_APROX, round(similitud, 2))
    return None


def conciliar(movimientos: list[Movimiento], trxs: list[dict], tolerancia: timedelta,
              dias_sin_hora: int = 1, similitud_min: float = 0.9,
              nombres_enviada: tuple[str, ...] = ('tenpo',)) -> tuple[list[dict], list[dict]]:
    """Empareja movimientos con Trx (por md5sum). Devuelve (pares, no_conciliados).

    'completar_nombre' trae el nombre de la contraparte tal como viene en la cartola, que se
    escribe en Trx.name_origen al conciliar (abonos: depositante; cargos: destinatario en vez de
    "Tenpo"). None si la cartola no trae nombre.
    """
    trx_por_md5 = {str(trx['md5sum']): trx for trx in trxs if trx.get('md5sum')}
    no_conciliados = []
    candidatos = []
    for indice, movimiento in enumerate(movimientos):
        motivo = motivo_no_conciliable(movimiento)
        if motivo:
            no_conciliados.append({**movimiento.a_dict(), 'motivo': motivo})
            continue
        for md5sum, trx in trx_por_md5.items():
            evaluacion = _evaluar(movimiento, trx, tolerancia, dias_sin_hora, similitud_min, nombres_enviada)
            if evaluacion:
                candidatos.append((evaluacion, indice, trx['date_trx'], md5sum))

    pares = []
    movimientos_usados, trx_usadas = set(), set()
    # Orden: criterio, días de diferencia y luego date_trx (el momento en
    # que se procesó la operación); md5sum e índice solo hacen el orden determinista.
    for evaluacion, indice, fecha_trx, md5sum in sorted(candidatos, key=lambda c: (c[0][:3], c[2], c[3], c[1])):
        if indice in movimientos_usados or md5sum in trx_usadas:
            continue
        movimientos_usados.add(indice)
        trx_usadas.add(md5sum)
        movimiento = movimientos[indice]
        trx = trx_por_md5[md5sum]
        pares.append({
            'md5sum': md5sum,
            'trx_id': trx.get('id'),
            'linea': movimiento.linea,
            'monto': movimiento.monto,
            'tipo': movimiento.tipo,
            'criterio': evaluacion[3],
            'rut': movimiento.rut,
            'contraparte': movimiento.contraparte,
            'similitud_nombre': evaluacion[4],
            'fecha_cartola': movimiento.a_dict()['fecha'],
            'fecha_trx': fecha_trx.isoformat(sep=' '),
            'completar_nombre': (movimiento.contraparte or '').strip() or None,
        })

    ya_reportados = {item['linea'] for item in no_conciliados}
    for indice, movimiento in enumerate(movimientos):
        if indice not in movimientos_usados and movimiento.linea not in ya_reportados:
            no_conciliados.append({**movimiento.a_dict(), 'motivo': 'sin_coincidencia'})
    no_conciliados.sort(key=lambda item: item['linea'])
    pares.sort(key=lambda item: item['linea'])
    return pares, no_conciliados


DIAS_DIAGNOSTICO = 3


def _fmt_monto(monto) -> str:
    return '$' + f'{int(monto or 0):,}'.replace(',', '.')


def _fmt_fecha(valor) -> str:
    return valor.strftime('%Y-%m-%d %H:%M') if isinstance(valor, datetime) else str(valor)


def diagnosticar(movimiento: Movimiento, trxs: list[dict], md5_usados: set[str], dias_sin_hora: int,
                 similitud_min: float, nombres_enviada: tuple[str, ...]) -> list[str]:
    """Explica por qué un movimiento no concilió: revisa las Trx del mismo monto a ±3 días.

    trxs incluye también las ya conciliadas, para poder decirlo. Devuelve líneas para el log.
    """
    cercanas = []
    for trx in trxs:
        fecha_trx = trx.get('date_trx')
        if not isinstance(fecha_trx, datetime) or int(trx.get('amount') or 0) != movimiento.monto:
            continue
        dias = (fecha_trx.date() - movimiento.fecha.date()).days
        if abs(dias) <= DIAS_DIAGNOSTICO:
            cercanas.append((abs(dias), fecha_trx, dias, trx))
    if not cercanas:
        return [f'ninguna Trx de {_fmt_monto(movimiento.monto)} entre '
                f'{(movimiento.fecha - timedelta(days=DIAS_DIAGNOSTICO)):%Y-%m-%d} y '
                f'{(movimiento.fecha + timedelta(days=DIAS_DIAGNOSTICO)):%Y-%m-%d}']

    lineas = []
    for _, fecha_trx, dias, trx in sorted(cercanas, key=lambda c: (c[0], c[1]))[:5]:
        motivos = []
        if str(trx.get('reconciliation_status') or 'unreconciled') != 'unreconciled':
            motivos.append('ya estaba conciliada')
        if str(trx.get('md5sum') or '') in md5_usados:
            motivos.append('la tomó otro movimiento de la cartola')
        if not trx.get('md5sum'):
            motivos.append('no tiene md5sum')
        enviada = es_enviada(trx)
        if movimiento.tipo and movimiento.tipo != (CARGO if enviada else ABONO):
            motivos.append(f"dirección distinta (cartola={movimiento.tipo}, trx_type={trx.get('trx_type')!r})")
        if not 0 <= dias <= dias_sin_hora:
            motivos.append(f'fecha fuera de ventana: la Trx está {dias:+d} día(s) respecto de la cartola '
                           f'(se acepta de 0 a +{dias_sin_hora})')
        if not (enviada and nombre_pendiente(trx, nombres_enviada)):
            similitud = similitud_nombre(movimiento.contraparte, trx.get('name_origen'))
            if similitud < similitud_min:
                motivos.append(f"nombre distinto: similitud {similitud:.0%} < {similitud_min:.0%} "
                               f"({normalizar_nombre(movimiento.contraparte)!r} vs "
                               f"{normalizar_nombre(trx.get('name_origen'))!r})")
        lineas.append(
            f"Trx md5={trx.get('md5sum')} {_fmt_fecha(fecha_trx)} {_fmt_monto(trx.get('amount'))} "
            f"trx_type={trx.get('trx_type')!r} name_origen={trx.get('name_origen')!r} "
            f"-> {'; '.join(motivos) or 'cumple las reglas (revisar desempate)'}"
        )
    return lineas


def _log_movimientos(id_conciliacion: int, movimientos: list[Movimiento], pares: list[dict],
                     no_conciliados: list[dict], trxs_diagnostico: list[dict]) -> None:
    """Una línea por movimiento con su resultado y, si no concilió, las Trx cercanas y el motivo."""
    pares_por_linea = {par['linea']: par for par in pares}
    motivo_por_linea = {item['linea']: item['motivo'] for item in no_conciliados}
    md5_usados = {par['md5sum'] for par in pares}
    for movimiento in movimientos:
        cabecera = (f"Conciliación {id_conciliacion} | línea {movimiento.linea} "
                    f"{movimiento.a_dict()['fecha']} {movimiento.tipo or '¿tipo?'} "
                    f"{_fmt_monto(movimiento.monto)} {movimiento.contraparte or movimiento.descripcion!r}")
        par = pares_por_linea.get(movimiento.linea)
        if par:
            logger.info(f"{cabecera} -> CONCILIADO con md5={par['md5sum']} (Trx {par['fecha_trx']}, "
                        f"criterio {par['criterio']}, similitud {par['similitud_nombre']})")
            continue
        logger.info(f"{cabecera} -> SIN CONCILIAR ({motivo_por_linea.get(movimiento.linea, 'sin_coincidencia')})")
        for linea in diagnosticar(movimiento, trxs_diagnostico, md5_usados, config.DIAS_SIN_HORA,
                                  config.SIMILITUD_NOMBRE_MIN, config.NOMBRES_ENVIADA):
            logger.info(f'    {linea}')


def _log_resumen_clientes(cursor, tabla_trx: str, desde: datetime, hasta: datetime, client_id: str) -> None:
    """Si no hay Trx para el cliente, muestra qué client_id sí tienen Trx en el período."""
    cursor.execute(
        f"""
        SELECT client_id, reconciliation_status, COUNT(*) AS cantidad
        FROM {tabla_trx} WHERE date_trx BETWEEN %s AND %s
        GROUP BY client_id, reconciliation_status ORDER BY client_id
        """,
        (desde, hasta),
    )
    filas = cursor.fetchall() or []
    if not filas:
        logger.warning(f'No hay ninguna Trx (de ningún cliente) entre {desde} y {hasta}')
        return
    detalle = ', '.join(f"client_id={f['client_id']} {f['reconciliation_status']}: {f['cantidad']}" for f in filas)
    logger.warning(f'Trx en el período para todos los clientes (se buscó client_id={client_id}): {detalle}')


def agrupar_ganancias(ganancias: list[Movimiento], desde_exclusivo: date | None = None) -> dict[str, dict[str, int]]:
    """{'2026-10': {'2026-10-01': 709, ...}}. Omite días <= desde_exclusivo (ya en el saldo de apertura).

    Si la cartola repite un día, se suman sus líneas.
    """
    grupos: dict[str, dict[str, int]] = {}
    for ganancia in ganancias:
        dia = ganancia.fecha.date()
        if desde_exclusivo is not None and dia <= desde_exclusivo:
            continue
        por_dia = grupos.setdefault(dia.strftime('%Y-%m'), {})
        por_dia[dia.isoformat()] = por_dia.get(dia.isoformat(), 0) + int(ganancia.monto)
    return grupos


def md5_ganancia(client_id, periodo: str) -> str:
    return hashlib.md5(f'ganancia:{client_id}:{periodo}'.encode()).hexdigest()


def _dias_previos(metadata) -> dict[str, int]:
    if isinstance(metadata, (str, bytes)):
        try:
            metadata = json.loads(metadata)
        except ValueError:
            return {}
    dias = metadata.get('dias') if isinstance(metadata, dict) else None
    return {str(k): int(v) for k, v in dias.items()} if isinstance(dias, dict) else {}


def registrar_ganancias(cursor, tabla_trx: str, client_id, ganancias: list[Movimiento],
                        id_conciliacion: int) -> list[dict]:
    """Crea o actualiza una Trx de ganancia por mes. Devuelve el resumen para reconciliations.result."""
    cursor.execute(
        f"SELECT MAX(date_trx) AS fecha FROM {tabla_trx} WHERE client_id = %s AND trx_type = %s",
        (client_id, config.TIPO_TRX_APERTURA),
    )
    fila_apertura = cursor.fetchone() or {}
    apertura = fila_apertura.get('fecha')
    desde_exclusivo = apertura.date() if isinstance(apertura, datetime) else None
    grupos = agrupar_ganancias(ganancias, desde_exclusivo)
    omitidas = len(ganancias) - sum(len(dias) for dias in grupos.values())
    if omitidas:
        logger.info(f'Conciliación {id_conciliacion}: {omitidas} día(s) de ganancia hasta el saldo de apertura '
                    f'({desde_exclusivo}) se omiten')

    resumen = []
    for periodo, dias in sorted(grupos.items()):
        md5sum = md5_ganancia(client_id, periodo)
        cursor.execute(
            f"SELECT id, metadata FROM {tabla_trx} WHERE client_id = %s AND md5sum = %s FOR UPDATE",
            (client_id, md5sum),
        )
        existente = cursor.fetchone()
        combinados = {**_dias_previos(existente.get('metadata') if existente else None), **dias}
        monto = sum(combinados.values())
        ultimo_dia = max(combinados)
        fecha = datetime.fromisoformat(ultimo_dia).replace(hour=23, minute=59, second=59)
        metadata = json.dumps({
            'origen': 'conciliador', 'tipo': 'ganancia_diaria', 'periodo': periodo,
            'reconciliation_id': id_conciliacion, 'dias': dict(sorted(combinados.items())),
        })
        comentario = f'{config.NOMBRE_GANANCIA} {periodo} ({len(combinados)} días)'
        if existente:
            cursor.execute(
                f"""
                UPDATE {tabla_trx}
                SET amount = %s, date_trx = %s, metadata = %s, comment = %s,
                    reconciliation_status = 'reconciled', reconciliation_id = %s
                WHERE id = %s
                """,
                (monto, fecha, metadata, comentario, id_conciliacion, existente['id']),
            )
            accion = 'actualizada'
        else:
            cursor.execute(
                f"""
                INSERT INTO {tabla_trx}
                    (metadata, name_origen, amount, comment, date_trx, md5sum, created_at, client_id,
                     trx_type, reconciliation_status, reconciliation_id)
                VALUES (%s, %s, %s, %s, %s, %s, NOW(), %s, %s, 'reconciled', %s)
                """,
                (metadata, config.NOMBRE_GANANCIA, monto, comentario, fecha, md5sum, client_id,
                 config.TIPO_TRX_GANANCIA, id_conciliacion),
            )
            accion = 'creada'
        logger.info(f'Conciliación {id_conciliacion}: ganancia {periodo} {accion}: {_fmt_monto(monto)} '
                    f'({len(combinados)} días, md5={md5sum})')
        resumen.append({'periodo': periodo, 'dias': len(combinados), 'monto': monto,
                        'md5sum': md5sum, 'accion': accion})
    return resumen


def separar_ganancias(movimientos: list[Movimiento]) -> tuple[list[Movimiento], list[Movimiento]]:
    """(transferencias, ganancias)."""
    return ([m for m in movimientos if m.categoria != GANANCIA],
            [m for m in movimientos if m.categoria == GANANCIA])


def _cliente_trx(cursor, tenant_uid: str) -> str:
    cursor.execute("SELECT client_id FROM accounts WHERE tenant_uid = %s LIMIT 1", (tenant_uid,))
    cuenta = cursor.fetchone()
    if cuenta and cuenta.get('client_id'):
        return str(cuenta['client_id'])
    if config.TRX_CLIENT_ID:
        logger.warning(f'El tenant {tenant_uid} no tiene fila en accounts; se usa TRX_CLIENT_ID={config.TRX_CLIENT_ID}')
        return config.TRX_CLIENT_ID
    raise SolicitudInvalida(f'El tenant {tenant_uid} no tiene cuenta asociada')


def _validar_mensaje(mensaje: dict) -> tuple[int, str, str, str]:
    try:
        id_conciliacion = int(mensaje['reconciliation_id'])
        tenant_uid = str(mensaje['tenant_uid']).strip()
        bucket = str(mensaje['bucket']).strip()
        key = str(mensaje['key']).strip()
    except (KeyError, TypeError, ValueError) as error:
        raise SolicitudInvalida(f'Mensaje inválido: {error}') from error
    if not (tenant_uid and bucket and key):
        raise SolicitudInvalida('Mensaje inválido: campos vacíos')
    return id_conciliacion, tenant_uid, bucket, key


def procesar(mensaje: dict, forzar: bool = False) -> None:
    """Procesa una solicitud. Lanza SolicitudInvalida (permanente) u otras excepciones (transitorias).

    forzar=True vuelve a procesar una solicitud ya conciliada (comando reprocesar.py).
    """
    id_conciliacion, tenant_uid, bucket, key = _validar_mensaje(mensaje)

    with transaccion() as db, db.cursor() as cursor:
        cursor.execute("SELECT id, tenant_uid, status FROM reconciliations WHERE id = %s", (id_conciliacion,))
        solicitud = cursor.fetchone()
    if not solicitud or solicitud['tenant_uid'] != tenant_uid:
        raise SolicitudInvalida(f'La conciliación {id_conciliacion} no existe para el tenant')
    if solicitud['status'] == 'reconciled' and not forzar:
        logger.info(f'Conciliación {id_conciliacion} ya procesada; se ignora el mensaje repetido')
        return

    logger.info(f'Conciliación {id_conciliacion}: tenant={tenant_uid} archivo=s3://{bucket}/{key}'
                f'{" (reproceso forzado)" if forzar else ""}')
    contenido = descargar_pdf(bucket, key)
    try:
        movimientos = extraer_movimientos(contenido)
    except ValueError as error:
        raise SolicitudInvalida(str(error)) from error
    except Exception as error:
        raise SolicitudInvalida(f'No se pudo leer el PDF: {type(error).__name__}') from error
    movimientos, ganancias = separar_ganancias(movimientos)
    logger.info(f'Conciliación {id_conciliacion}: {len(movimientos)} movimientos y '
                f'{len(ganancias)} día(s) de ganancia en la cartola')
    for movimiento in movimientos:
        logger.debug(f'Conciliación {id_conciliacion} | movimiento leído: {movimiento.a_dict()}')

    tolerancia = timedelta(minutes=config.TOLERANCIA_MINUTOS)
    conciliables = [m for m in movimientos if not motivo_no_conciliable(m)]
    tabla_trx = f"{citar(config.SCHEMA_TRX)}.{citar('Trx')}"

    if not conciliables and movimientos:
        logger.warning(f'Conciliación {id_conciliacion}: ningún movimiento tiene hora+RUT ni contraparte; '
                       'no hay con qué conciliar')

    with transaccion() as db, db.cursor() as cursor:
        trxs = []
        trxs_diagnostico = []
        client_id = None
        if conciliables or ganancias:
            client_id = _cliente_trx(cursor, tenant_uid)
        if conciliables:
            # Ventana que cubre ambos criterios (±tolerancia y hasta N días después).
            margen = max(tolerancia, timedelta(days=config.DIAS_SIN_HORA + 1))
            desde = min(m.fecha for m in conciliables) - tolerancia
            hasta = max(m.fecha for m in conciliables) + margen
            cursor.execute(
                f"""
                SELECT * FROM {tabla_trx}
                WHERE client_id = %s AND reconciliation_status = 'unreconciled'
                  AND date_trx BETWEEN %s AND %s
                FOR UPDATE
                """,
                (client_id, desde, hasta),
            )
            trxs = cursor.fetchall() or []
            logger.info(f'Conciliación {id_conciliacion}: client_id={client_id}, Trx sin conciliar entre '
                        f'{desde:%Y-%m-%d %H:%M} y {hasta:%Y-%m-%d %H:%M}: {len(trxs)}')

            # Para el diagnóstico: Trx del cliente a ±3 días, incluidas las ya conciliadas.
            cursor.execute(
                f"""
                SELECT * FROM {tabla_trx}
                WHERE client_id = %s AND date_trx BETWEEN %s AND %s
                ORDER BY date_trx
                """,
                (client_id, min(m.fecha for m in conciliables) - timedelta(days=DIAS_DIAGNOSTICO),
                 max(m.fecha for m in conciliables) + timedelta(days=DIAS_DIAGNOSTICO + 1)),
            )
            trxs_diagnostico = cursor.fetchall() or []
            if not trxs:
                _log_resumen_clientes(cursor, tabla_trx, desde, hasta, client_id)

        pares, no_conciliados = conciliar(
            movimientos, trxs, tolerancia,
            dias_sin_hora=config.DIAS_SIN_HORA, similitud_min=config.SIMILITUD_NOMBRE_MIN,
            nombres_enviada=config.NOMBRES_ENVIADA,
        )
        _log_movimientos(id_conciliacion, movimientos, pares, no_conciliados, trxs_diagnostico)
        if pares:
            md5s = [par['md5sum'] for par in pares]
            cursor.execute(
                f"UPDATE {tabla_trx} SET reconciliation_status = 'reconciled', reconciliation_id = %s "
                f"WHERE client_id = %s AND md5sum IN ({', '.join(['%s'] * len(md5s))})",
                (id_conciliacion, client_id, *md5s),
            )
        # Deja name_origen igual a la cartola (ej. 'Enrique Andresgaraycabezas' -> 'Enrique Andres
        # Garay Cabezas', 'Tenpo' -> destinatario). Solo cuenta las filas que realmente cambian.
        nombres_completados = 0
        for par in pares:
            if not par['completar_nombre']:
                continue
            cursor.execute(
                f"""
                UPDATE {tabla_trx} SET name_origen = %s
                WHERE client_id = %s AND md5sum = %s
                  AND NOT (BINARY COALESCE(name_origen, '') = BINARY %s)
                """,
                (par['completar_nombre'], client_id, par['md5sum'], par['completar_nombre']),
            )
            nombres_completados += cursor.rowcount
            if cursor.rowcount:
                logger.info(f"Conciliación {id_conciliacion}: name_origen de md5={par['md5sum']} "
                            f"-> {par['completar_nombre']!r}")

        ganancias_registradas = (
            registrar_ganancias(cursor, tabla_trx, client_id, ganancias, id_conciliacion) if ganancias else []
        )

        resultado = {
            'parser': 'generico',
            'tolerancia_min': config.TOLERANCIA_MINUTOS,
            'dias_sin_hora': config.DIAS_SIN_HORA,
            'similitud_nombre_min': config.SIMILITUD_NOMBRE_MIN,
            'movimientos': len(movimientos),
            'conciliados': len(pares),
            'nombres_completados': nombres_completados,
            'no_conciliados': len(no_conciliados),
            'pares': pares[:MAX_DETALLE_RESULTADO],
            'detalle_no_conciliados': no_conciliados[:MAX_DETALLE_RESULTADO],
            'ganancias': ganancias_registradas,
        }
        cursor.execute(
            """
            UPDATE reconciliations
            SET status = 'reconciled', result = %s, error_detail = NULL, processed_at = NOW()
            WHERE id = %s
            """,
            (json.dumps(resultado, ensure_ascii=False, default=str), id_conciliacion),
        )
    logger.info(f'Conciliación {id_conciliacion}: {len(pares)} de {len(movimientos)} movimientos conciliados')


def procesar_ganancias(mensaje: dict) -> list[dict]:
    """Solo registra la ganancia diaria de una cartola ya procesada (relleno retroactivo).

    No toca la conciliación de transferencias ni el resto de reconciliations.result: solo
    agrega/reemplaza result.ganancias.
    """
    id_conciliacion, tenant_uid, bucket, key = _validar_mensaje(mensaje)
    with transaccion() as db, db.cursor() as cursor:
        cursor.execute("SELECT id, tenant_uid FROM reconciliations WHERE id = %s", (id_conciliacion,))
        solicitud = cursor.fetchone()
    if not solicitud or solicitud['tenant_uid'] != tenant_uid:
        raise SolicitudInvalida(f'La conciliación {id_conciliacion} no existe para el tenant')
    try:
        _, ganancias = separar_ganancias(extraer_movimientos(descargar_pdf(bucket, key)))
    except ValueError as error:
        raise SolicitudInvalida(str(error)) from error
    if not ganancias:
        logger.info(f'Conciliación {id_conciliacion}: la cartola no trae ganancia diaria')
        return []
    tabla_trx = f"{citar(config.SCHEMA_TRX)}.{citar('Trx')}"
    with transaccion() as db, db.cursor() as cursor:
        client_id = _cliente_trx(cursor, tenant_uid)
        registradas = registrar_ganancias(cursor, tabla_trx, client_id, ganancias, id_conciliacion)
        cursor.execute(
            """
            UPDATE reconciliations
            SET result = JSON_SET(COALESCE(result, JSON_OBJECT()), '$.ganancias', CAST(%s AS JSON))
            WHERE id = %s
            """,
            (json.dumps(registradas), id_conciliacion),
        )
    return registradas


def marcar_error(mensaje: dict, detalle: str) -> None:
    try:
        id_conciliacion = int(mensaje.get('reconciliation_id'))
    except (TypeError, ValueError):
        logger.error(f'Mensaje sin reconciliation_id válido: {detalle}')
        return
    with transaccion() as db, db.cursor() as cursor:
        cursor.execute(
            """
            UPDATE reconciliations
            SET status = 'error', error_detail = %s, processed_at = NOW()
            WHERE id = %s AND status <> 'reconciled'
            """,
            (detalle[:MAX_DETALLE_ERROR], id_conciliacion),
        )
