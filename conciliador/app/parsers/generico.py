"""Parser genérico de cartolas chilenas en columnas (Fecha / Descripción / [Tipo] / Cargos / Abonos / [Saldo]).

Trabaja sobre el texto en modo layout de pypdf, donde las columnas quedan separadas por
dos o más espacios:
- Cada línea que empieza con una fecha (dd/mm/aaaa, dd-mm-aaaa o dd/mm) es un movimiento.
- Los montos se leen de las columnas finales, en formato chileno con o sin "$" (1.234.567).
- Si hay encabezado con "Cargos"/"Abonos"/"Saldo", cada monto se asigna a la columna más
  cercana. Sin encabezado, el penúltimo monto es el movimiento y el último el saldo, y
  cargo/abono sale de la variación del saldo o de palabras clave.
- Hora y RUT se extraen si la cartola los trae (ej. Tenpo no los trae).
- La "Ganancia diaria" (rentabilidad) se entrega con categoria=GANANCIA: no se concilia, el
  conciliador la suma en una Trx mensual. CONCILIACION_IGNORAR descarta otras líneas.
- Las fechas sin año (dd/mm) toman el año del período ("Hasta dd/mm/aaaa"): una cartola de
  diciembre emitida en enero no debe quedar con el año siguiente.
"""
import os
import re
from datetime import date, datetime, timedelta

from parsers.modelo import Movimiento, ABONO, CARGO, GANANCIA

_FECHA_INICIO = re.compile(r'^\s*(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?(?=\s|$)')
_FECHA_COMPLETA = re.compile(r'\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b')
_HORA = re.compile(r'\b([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?\b')
_RUT = re.compile(r'\b(\d{1,2}\.?\d{3}\.?\d{3}-[\dkK])\b')
_MONTO = re.compile(r'^(-)?\s*\$?\s*(-)?\s*(\d{1,3}(?:\.\d{3})+|\d{1,3})(?:,\d{1,2})?\s*(-)?$')
# Columnas en modo layout: segmentos separados por 2+ espacios.
_SEGMENTO = re.compile(r'\S+(?: \S+)*')
_CONTRAPARTE = re.compile(r'^(?:transferencia|traspaso|transf\.?)\s+(?:de|desde|a|hacia|para)\s+(.+)$', re.IGNORECASE)
_FILA_SALDO = re.compile(r'^saldo\b', re.IGNORECASE)
_HASTA = re.compile(r'\bhasta\s+(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b', re.IGNORECASE)
# Días de gracia: una cartola puede listar movimientos de días previos al período (ej. 30/09 en
# la de octubre), pero nunca posteriores a "Hasta" más esto.
_DIAS_GRACIA_PERIODO = 7

_PALABRAS_ABONO = ('abono', 'deposito', 'depósito', 'recibida', 'transferencia de', 'traspaso de', 'carga de saldo')
_PALABRAS_CARGO = ('cargo', 'pago', 'giro', 'enviada', 'transferencia a', 'traspaso a', 'transf a', 'compra',
                   'comision', 'comisión', 'inversión', 'inversion')
_COLUMNAS_MONTO = ('cargos', 'abonos', 'saldo')

def _patrones(variable: str, defecto: str) -> tuple[str, ...]:
    return tuple(p.strip().lower() for p in os.getenv(variable, defecto).split(',') if p.strip())


# Rentabilidad diaria de la cuenta: se entrega como GANANCIA (no se concilia).
GANANCIA_PATRONES = _patrones('CONCILIACION_GANANCIA', 'ganancia diaria')
# Otras líneas que no son transferencias del curso y se descartan.
IGNORAR = _patrones('CONCILIACION_IGNORAR', '')


def normalizar_rut(rut: str | None) -> str | None:
    """'12.345.678-k' -> '12345678K'. None si no es un RUT con dígito verificador válido."""
    if not rut:
        return None
    limpio = re.sub(r'[^0-9kK]', '', rut).upper().lstrip('0')
    if len(limpio) < 2:
        return None
    cuerpo, dv = limpio[:-1], limpio[-1]
    if not cuerpo.isdigit():
        return None
    suma, factor = 0, 2
    for digito in reversed(cuerpo):
        suma += int(digito) * factor
        factor = 2 if factor == 7 else factor + 1
    esperado = 11 - (suma % 11)
    dv_esperado = {11: '0', 10: 'K'}.get(esperado, str(esperado))
    return limpio if dv == dv_esperado else None


def _monto(texto: str) -> int | None:
    coincidencia = _MONTO.match(texto.strip())
    if not coincidencia:
        return None
    valor = int(coincidencia.group(3).replace('.', ''))
    negativo = coincidencia.group(1) or coincidencia.group(2) or coincidencia.group(4)
    return -valor if negativo else valor


def _anio_por_defecto(texto: str) -> int:
    """Año del período de la cartola: la fecha completa más reciente del documento."""
    anios = [int(m.group(3)) for m in _FECHA_COMPLETA.finditer(texto)]
    return max(anios) if anios else datetime.now().year


def _fin_periodo(texto: str) -> date | None:
    """Fecha "Hasta" del período de la cartola, si la trae."""
    coincidencia = _HASTA.search(texto)
    if not coincidencia:
        return None
    try:
        return date(int(coincidencia.group(3)), int(coincidencia.group(2)), int(coincidencia.group(1)))
    except ValueError:
        return None


def _anio_sin_informar(dia: int, mes: int, anio_defecto: int, hasta: date | None) -> int:
    """Año de una fecha dd/mm: el del período; si quedaría después del período, el anterior."""
    if hasta is None:
        return anio_defecto
    try:
        if date(hasta.year, mes, dia) > hasta + timedelta(days=_DIAS_GRACIA_PERIODO):
            return hasta.year - 1
    except ValueError:
        pass
    return hasta.year


def _encabezado(linea: str) -> dict[str, float] | None:
    """Centro de cada columna de montos si la línea es el encabezado de la tabla."""
    minuscula = linea.lower()
    if 'fecha' not in minuscula or not ('cargo' in minuscula or 'abono' in minuscula):
        return None
    columnas = {}
    for segmento in _SEGMENTO.finditer(minuscula):
        nombre = segmento.group(0)
        for columna in _COLUMNAS_MONTO:
            if nombre.startswith(columna[:-1]):  # cargo(s), abono(s), saldo(s)
                columnas[columna] = (segmento.start() + segmento.end()) / 2
    return columnas or None


def _tipo_por_descripcion(texto: str) -> str | None:
    texto = texto.lower()
    if any(palabra in texto for palabra in _PALABRAS_ABONO):
        return ABONO
    if any(palabra in texto for palabra in _PALABRAS_CARGO):
        return CARGO
    return None


def extraer(texto: str) -> list[Movimiento]:
    anio_defecto = _anio_por_defecto(texto)
    hasta = _fin_periodo(texto)
    columnas: dict[str, float] | None = None
    movimientos: list[Movimiento] = []
    saldo_anterior: int | None = None

    for numero, linea in enumerate(texto.splitlines(), start=1):
        encabezado = _encabezado(linea)
        if encabezado:
            columnas = encabezado
            continue
        fecha = _FECHA_INICIO.match(linea)
        if not fecha:
            continue
        dia, mes, anio = int(fecha.group(1)), int(fecha.group(2)), fecha.group(3)
        anio = int(anio) if anio else _anio_sin_informar(dia, mes, anio_defecto, hasta)
        if anio < 100:
            anio += 2000

        # Hora y RUT se quitan de la línea (manteniendo posiciones) antes de leer columnas.
        resto = ' ' * fecha.end() + linea[fecha.end():]
        hora = _HORA.search(resto)
        if hora:
            resto = resto[:hora.start()] + ' ' * (hora.end() - hora.start()) + resto[hora.end():]
        rut = _RUT.search(resto)
        if rut:
            resto = resto[:rut.start()] + ' ' * (rut.end() - rut.start()) + resto[rut.end():]

        segmentos = [(s.group(0), (s.start() + s.end()) / 2) for s in _SEGMENTO.finditer(resto)]
        montos: list[tuple[int, float]] = []
        while segmentos:
            valor = _monto(segmentos[-1][0])
            if valor is None:
                break
            montos.insert(0, (valor, segmentos[-1][1]))
            segmentos.pop()
        if not montos:
            continue
        descripcion = segmentos[0][0] if segmentos else ''
        texto_tipo = ' '.join(s[0] for s in segmentos[1:])

        if _FILA_SALDO.match(descripcion):
            saldo_anterior = montos[-1][0]
            continue
        # Se mira la línea completa: en algunos PDF "Ganancia" y "diaria" quedan en columnas distintas.
        texto_linea = ' '.join(s[0] for s in segmentos).lower()
        es_ganancia = any(patron in texto_linea for patron in GANANCIA_PATRONES)
        if not es_ganancia and any(patron in texto_linea for patron in IGNORAR):
            continue

        monto, tipo, saldo = None, None, None
        if columnas:
            for valor, centro in montos:
                columna = min(columnas, key=lambda c: abs(columnas[c] - centro))
                if columna == 'saldo':
                    saldo = valor
                elif monto is None:
                    monto, tipo = valor, (CARGO if columna == 'cargos' else ABONO)
        else:
            saldo = montos[-1][0] if len(montos) >= 2 else None
            monto = montos[-2][0] if len(montos) >= 2 else montos[0][0]
        if monto is None:
            continue
        if monto < 0:
            tipo, monto = CARGO, -monto
        elif tipo is None and saldo is not None and saldo_anterior is not None:
            if saldo - saldo_anterior == monto:
                tipo = ABONO
            elif saldo_anterior - saldo == monto:
                tipo = CARGO
        if es_ganancia:
            tipo = ABONO
        elif tipo is None:
            tipo = _tipo_por_descripcion(f'{descripcion} {texto_tipo}')
        if saldo is not None:
            saldo_anterior = saldo
        if monto == 0:
            continue

        try:
            momento = datetime(
                anio, mes, dia,
                int(hora.group(1)) if hora else 0,
                int(hora.group(2)) if hora else 0,
                int(hora.group(3) or 0) if hora else 0,
            )
        except ValueError:
            continue

        if es_ganancia:
            # "Ganancia diaria al 01/10/2026": la fecha completa de la descripción manda.
            completa = _FECHA_COMPLETA.search(texto_linea)
            if completa:
                try:
                    momento = datetime(int(completa.group(3)), int(completa.group(2)), int(completa.group(1)))
                except ValueError:
                    pass
            movimientos.append(Movimiento(
                linea=numero, fecha=momento, tiene_hora=False, monto=monto, tipo=ABONO, rut=None,
                descripcion=' '.join(s[0] for s in segmentos)[:200], categoria=GANANCIA,
            ))
            continue

        contraparte = _CONTRAPARTE.match(descripcion)
        movimientos.append(Movimiento(
            linea=numero,
            fecha=momento,
            tiene_hora=bool(hora),
            monto=monto,
            tipo=tipo,
            rut=normalizar_rut(rut.group(1)) if rut else None,
            descripcion=descripcion[:200],
            contraparte=contraparte.group(1).strip()[:200] if contraparte else None,
        ))
    return movimientos
