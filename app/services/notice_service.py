import json
import logging
from datetime import datetime
from typing import Any

from services.configuration_service import ConfigurationService, CONFIGURATION_DATABASE
from services.database import get_db_connection


class NoticeService:
    """Avisos por tenant; el estado de lectura es por tenant y máquina."""

    @staticmethod
    def _normalize_notice(row: dict) -> dict:
        def format_date(value):
            return value.isoformat(sep=' ') if isinstance(value, datetime) else value

        return {
            'id': row['id'],
            'title': row['title'],
            'message': row['message'],
            'severity': row.get('severity', 'info'),
            'created_at': format_date(row.get('created_at')),
            'read_at': format_date(row.get('read_at')),
            'is_read': row.get('read_at') is not None,
        }

    def list(self, tenant_uid: Any, machine: dict | None = None) -> list[dict]:
        tenant_uid = ConfigurationService.normalize_tenant_uuid(tenant_uid)
        normalized_machine = ConfigurationService.normalize_machine(machine)
        machine_hash = ConfigurationService.machine_hash(normalized_machine)

        with get_db_connection(database=CONFIGURATION_DATABASE) as db:
            with db.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT n.id, n.title, n.message, n.severity, n.created_at, r.read_at
                    FROM notices n
                    LEFT JOIN notice_reads r
                        ON r.notice_id = n.id AND r.tenant_uid = n.tenant_uid AND r.machine_hash = %s
                    WHERE n.tenant_uid = %s
                    ORDER BY n.created_at DESC, n.id DESC
                    """,
                    (machine_hash, tenant_uid),
                )
                rows = cursor.fetchall() or []
        return [self._normalize_notice(row) for row in rows]

    def unread_count(self, tenant_uid: Any, machine: dict | None = None) -> int:
        tenant_uid = ConfigurationService.normalize_tenant_uuid(tenant_uid)
        normalized_machine = ConfigurationService.normalize_machine(machine)
        machine_hash = ConfigurationService.machine_hash(normalized_machine)

        with get_db_connection(database=CONFIGURATION_DATABASE) as db:
            with db.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT COUNT(*) AS unread_count
                    FROM notices n
                    LEFT JOIN notice_reads r
                        ON r.notice_id = n.id AND r.tenant_uid = n.tenant_uid AND r.machine_hash = %s
                    WHERE n.tenant_uid = %s AND r.id IS NULL
                    """,
                    (machine_hash, tenant_uid),
                )
                row = cursor.fetchone() or {}
        return int(row.get('unread_count', 0))

    def mark_all_as_read(self, tenant_uid: Any, machine: dict | None = None) -> int:
        tenant_uid = ConfigurationService.normalize_tenant_uuid(tenant_uid)
        normalized_machine = ConfigurationService.normalize_machine(machine)
        machine_json = json.dumps(normalized_machine, ensure_ascii=False, separators=(',', ':'))
        machine_hash = ConfigurationService.machine_hash(normalized_machine)

        # La lectura se registra por (tenant, máquina); el usuario no interviene.
        with get_db_connection(database=CONFIGURATION_DATABASE) as db:
            with db.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT IGNORE INTO notice_reads (notice_id, tenant_uid, machine, machine_hash)
                    SELECT n.id, n.tenant_uid, %s, %s
                    FROM notices n
                    WHERE n.tenant_uid = %s
                    """,
                    (machine_json, machine_hash, tenant_uid),
                )
                updated = cursor.rowcount
        logging.info('Avisos marcados como leídos: tenant=%s máquina=%s', tenant_uid, machine_hash[:8])
        return updated

    def mark_as_read(self, tenant_uid: Any, notice_id: int, machine: dict | None = None) -> bool:
        """Marca un aviso del tenant como leído en la máquina. Retorna False si no existe."""
        tenant_uid = ConfigurationService.normalize_tenant_uuid(tenant_uid)
        normalized_machine = ConfigurationService.normalize_machine(machine)
        machine_json = json.dumps(normalized_machine, ensure_ascii=False, separators=(',', ':'))
        machine_hash = ConfigurationService.machine_hash(normalized_machine)

        with get_db_connection(database=CONFIGURATION_DATABASE) as db:
            with db.cursor() as cursor:
                cursor.execute(
                    'SELECT id FROM notices WHERE id = %s AND tenant_uid = %s',
                    (notice_id, tenant_uid),
                )
                if not cursor.fetchone():
                    return False
                cursor.execute(
                    """
                    INSERT IGNORE INTO notice_reads (notice_id, tenant_uid, machine, machine_hash)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (notice_id, tenant_uid, machine_json, machine_hash),
                )
        logging.info('Aviso %s marcado como leído: tenant=%s máquina=%s', notice_id, tenant_uid, machine_hash[:8])
        return True
