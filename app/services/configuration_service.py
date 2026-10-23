import json
import hashlib
import logging
import os
import re
import secrets
from typing import Any

from services.database import get_db_connection

CONFIGURATION_DATABASE = 'happytreasury'
MACHINE_COOKIE_NAME = 'happytreasury_machine'
MACHINE_COOKIE_MAX_AGE = int(os.environ.get('MACHINE_COOKIE_MAX_AGE', 10 * 365 * 24 * 60 * 60))
LEGACY_MACHINE_ID = 'legacy-tenant-default'
_MACHINE_ID_PATTERN = re.compile(r'^[A-Za-z0-9_-]{32,128}$')


class ConfigurationService:
    """Persistencia de configuración JSON aislada por tenant y máquina."""

    @staticmethod
    def tenant_uid_from_auth(data_auth: dict):
        """Obtiene el tenant desde la sesión o desde el client-id configurado."""
        client = data_auth.get('client') or {}
        candidates = (
            client.get('uuid'),
            client.get('tenant_uuid'),
            client.get('tenant_uid'),
            data_auth.get('tenant_uuid'),
            data_auth.get('tenant_uid'),
            os.environ.get('AUTH_CLIENT_ID'),
            client.get('id'),
        )
        for candidate in candidates:
            if candidate is not None and not isinstance(candidate, (dict, list)):
                value = str(candidate).strip()
                if value:
                    return value
        return None

    @staticmethod
    def normalize_tenant_uuid(tenant_uuid: Any) -> str:
        """Normaliza el tenant_uid entregado por el servicio de autenticación.

        La tabla existente lo define como VARCHAR(255), por lo que se conserva
        como identificador opaco en vez de imponer el formato UUID del paquete
        uuid.
        """
        normalized = str(tenant_uuid or '').strip()
        if not normalized or len(normalized) > 255:
            raise ValueError('tenant_uid debe ser un identificador no vacío de máximo 255 caracteres')
        return normalized

    @staticmethod
    def machine_from_request(request) -> tuple[dict, bool]:
        """Obtiene la identidad persistente del navegador y sus metadatos.

        No se usa la IP ni un identificador físico de hardware: la IP cambia con
        frecuencia y el navegador no puede entregar de forma fiable el número
        de serie de la placa madre. El identificador aleatorio de la cookie es
        estable para ese navegador y no expone información sensible.
        """
        machine_id = str(request.cookies.get(MACHINE_COOKIE_NAME, '')).strip()
        cookie_created = not bool(_MACHINE_ID_PATTERN.fullmatch(machine_id))
        if cookie_created:
            machine_id = secrets.token_urlsafe(32)

        machine = {
            'id': machine_id,
            'user_agent': str(request.headers.get('User-Agent', ''))[:512],
            'platform': str(request.headers.get('Sec-CH-UA-Platform', ''))[:128],
            'language': str(request.headers.get('Accept-Language', ''))[:128],
        }
        return machine, cookie_created

    @staticmethod
    def machine_cookie_kwargs() -> dict:
        """Opciones comunes para la cookie persistente de máquina."""
        return {
            'key': MACHINE_COOKIE_NAME,
            'max_age': MACHINE_COOKIE_MAX_AGE,
            'path': '/',
            'secure': True,
            'httponly': True,
            'samesite': 'Lax',
        }

    @staticmethod
    def set_machine_cookie(response, machine: dict) -> None:
        cookie_options = ConfigurationService.machine_cookie_kwargs()
        cookie_name = cookie_options.pop('key')
        response.set_cookie(cookie_name, machine['id'], **cookie_options)

    @staticmethod
    def normalize_machine(machine: dict | None) -> dict:
        if machine is None:
            machine = {'id': LEGACY_MACHINE_ID}
        if not isinstance(machine, dict):
            raise ValueError('machine debe ser un objeto JSON')

        machine_id = str(machine.get('id', '')).strip()
        if machine_id != LEGACY_MACHINE_ID and not _MACHINE_ID_PATTERN.fullmatch(machine_id):
            raise ValueError('machine.id no es válido')

        normalized = {'id': machine_id}
        for field, max_length in (
            ('user_agent', 512),
            ('platform', 128),
            ('language', 128),
        ):
            value = machine.get(field, '')
            normalized[field] = str(value)[:max_length] if value is not None else ''
        return normalized

    @staticmethod
    def machine_hash(machine: dict) -> str:
        machine_id = ConfigurationService.normalize_machine(machine)['id']
        return hashlib.sha256(machine_id.encode('utf-8')).hexdigest()

    def get(self, tenant_uuid: Any, machine: dict | None = None) -> dict:
        tenant_uuid = self.normalize_tenant_uuid(tenant_uuid)
        normalized_machine = self.normalize_machine(machine)
        machine_hash = self.machine_hash(normalized_machine)
        with get_db_connection(database=CONFIGURATION_DATABASE) as db:
            with db.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT data, version
                    FROM configuration
                    WHERE tenant_uid = %s AND machine_hash = %s
                    LIMIT 1
                    """,
                    (tenant_uuid, machine_hash),
                )
                row = cursor.fetchone()

        # La configuración es única por (tenant, máquina): una máquina sin
        # registro propio usa los valores por defecto, nunca la de otra máquina.
        if not row or row.get('data') is None:
            return {}

        value = row['data']
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            parsed = json.loads(value)
            if isinstance(parsed, dict):
                return parsed
        raise ValueError('La configuración almacenada debe ser un objeto JSON')

    def save(self, tenant_uuid: Any, configuration: dict, machine: dict | None = None) -> dict:
        tenant_uuid = self.normalize_tenant_uuid(tenant_uuid)
        if not isinstance(configuration, dict):
            raise ValueError('configuration debe ser un objeto JSON')
        normalized_machine = self.normalize_machine(machine)
        machine_json = json.dumps(
            normalized_machine,
            ensure_ascii=False,
            separators=(',', ':'),
        )
        machine_hash = self.machine_hash(normalized_machine)

        encoded_configuration = json.dumps(
            configuration,
            ensure_ascii=False,
            separators=(',', ':'),
        )

        with get_db_connection(database=CONFIGURATION_DATABASE) as db:
            with db.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO configuration (tenant_uid, machine, machine_hash, data, version)
                    VALUES (%s, %s, %s, %s, 1)
                    ON DUPLICATE KEY UPDATE
                        machine = VALUES(machine),
                        machine_hash = VALUES(machine_hash),
                        data = VALUES(data),
                        version = COALESCE(version, 0) + 1
                    """,
                    (tenant_uuid, machine_json, machine_hash, encoded_configuration),
                )
        logging.info(
            'Configuración guardada para tenant %s y máquina %s',
            tenant_uuid,
            normalized_machine['id'][:8],
        )
        return configuration
