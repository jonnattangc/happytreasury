import logging
import os
import re

from itsdangerous import BadSignature, URLSafeTimedSerializer

from services.database import get_db_connection

# Esquema compartido donde viven apoderados (user_type 2/3) y alumnos (user_type 1).
SCHEMA_GRAL: str = os.getenv('SCHEMA_GRAL_BD', 'gral-purpose')

TIPO_ALUMNO: int = 1
TIPO_MAMA: int = 2
TIPO_PAPA: int = 3
PARENTESCOS: dict = {TIPO_PAPA: 'papá', TIPO_MAMA: 'mamá'}

COOKIE_APODERADO: str = 'apoderado'
_SALT_COOKIE: str = 'apoderado'


def _rut_compacto(texto) -> str:
    """RUT sin puntos, guion ni espacios y con K mayúscula."""
    return re.sub(r'[^0-9K]', '', str(texto or '').upper())


def _calcular_dv(cuerpo: str) -> str:
    """Dígito verificador módulo 11."""
    suma, factor = 0, 2
    for digito in reversed(cuerpo):
        suma += int(digito) * factor
        factor = 2 if factor == 7 else factor + 1
    resto = 11 - (suma % 11)
    return {11: '0', 10: 'K'}.get(resto, str(resto))


def normalizar_rut(texto) -> str | None:
    """Devuelve el RUT como '15.173.188-7' (K mayúscula) o None si el formato es inválido.

    El DV no se exige: hay registros en gral-purpose con DV incorrecto y la
    validación real es que el RUT exista como apoderado.
    """
    if not re.fullmatch(r'[0-9.\-kK ]+', str(texto or '')):
        return None
    compacto = _rut_compacto(texto)
    if not re.fullmatch(r'\d{7,8}[0-9K]', compacto):
        return None
    cuerpo, dv = compacto[:-1], compacto[-1]
    if _calcular_dv(cuerpo) != dv:
        logging.warning("RUT con dígito verificador inválido; se busca igual")
    return f"{int(cuerpo):,}".replace(',', '.') + f"-{dv}"


class ApoderadoService:
    """Apoderados de gral-purpose.user y su sesión firmada en cookie."""

    def buscar(self, rut: str) -> dict | None:
        """Apoderado (papá/mamá) con todos sus hijos; None si el RUT no es apoderado."""
        with get_db_connection(database=SCHEMA_GRAL) as db:
            with db.cursor() as cursor:
                # Se compara el RUT sin formato para tolerar registros con puntos/guion distintos.
                cursor.execute(
                    """
                    SELECT a.name, a.user_type, h.id AS hijo_id, h.name AS hijo_nombre, h.course AS hijo_curso
                    FROM `user` a
                    LEFT JOIN `user` h ON h.id = a.hijo AND h.user_type = %s
                    WHERE a.user_type IN (%s, %s)
                      AND UPPER(REPLACE(REPLACE(REPLACE(a.rut, '.', ''), '-', ''), ' ', '')) = %s
                    ORDER BY h.name
                    """,
                    (TIPO_ALUMNO, TIPO_MAMA, TIPO_PAPA, _rut_compacto(rut)),
                )
                filas = cursor.fetchall()
        return self.armar(rut, filas)

    @staticmethod
    def armar(rut: str, filas: list) -> dict | None:
        """Construye el dict del apoderado desde las filas de la consulta."""
        if not filas:
            return None
        primera = filas[0]
        alumnos = []
        for fila in filas:
            if fila.get('hijo_id') is None:
                continue
            if any(alumno['id'] == fila['hijo_id'] for alumno in alumnos):
                continue
            alumnos.append({
                'id': int(fila['hijo_id']),
                'nombre': str(fila.get('hijo_nombre') or ''),
                'curso': str(fila.get('hijo_curso') or ''),
            })
        return {
            'rut': rut,
            'nombre': str(primera.get('name') or ''),
            'parentesco': PARENTESCOS.get(int(primera.get('user_type') or 0), ''),
            'alumnos': alumnos,
        }

    # ---- Cookie firmada ----

    @staticmethod
    def _serializador() -> URLSafeTimedSerializer:
        return URLSafeTimedSerializer(os.getenv('SECRET_KEY_CSRF', ''), salt=_SALT_COOKIE)

    @classmethod
    def set_cookie(cls, response, apoderado: dict, max_age: int) -> None:
        response.set_cookie(
            COOKIE_APODERADO, cls._serializador().dumps(apoderado),
            path='/', max_age=max_age or None,
            secure=True, httponly=True, samesite='Lax',
        )

    @staticmethod
    def borrar_cookie(response) -> None:
        response.set_cookie(COOKIE_APODERADO, '', path='/', max_age=0,
                            secure=True, httponly=True, samesite='Lax')

    @classmethod
    def desde_request(cls, request) -> dict | None:
        """Apoderado de la sesión actual (rut, nombre, parentesco, alumnos) o None."""
        valor = request.cookies.get(COOKIE_APODERADO)
        if not valor:
            return None
        try:
            datos = cls._serializador().loads(valor)
        except BadSignature:
            logging.warning("Cookie de apoderado con firma inválida")
            return None
        return datos if isinstance(datos, dict) else None
