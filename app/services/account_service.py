import logging
from typing import Any

from services.configuration_service import ConfigurationService, CONFIGURATION_DATABASE
from services.database import get_db_connection


class AccountService:
    """Cuenta bancaria y cliente de Trx asociados a cada tenant."""

    def get_by_tenant(self, tenant_uid: Any) -> dict | None:
        tenant_uid = ConfigurationService.normalize_tenant_uuid(tenant_uid)
        with get_db_connection(database=CONFIGURATION_DATABASE) as db:
            with db.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT client_id, holder_name, holder_rut, bank, account_type, account_number, email
                    FROM accounts
                    WHERE tenant_uid = %s
                    LIMIT 1
                    """,
                    (tenant_uid,),
                )
                return cursor.fetchone()

    def get_from_auth(self, data_auth: dict) -> dict | None:
        """Cuenta del tenant de la sesión; None si no existe o no se pudo leer."""
        tenant_uid = ConfigurationService.tenant_uid_from_auth(data_auth or {})
        if not tenant_uid:
            return None
        try:
            return self.get_by_tenant(tenant_uid)
        except Exception as error:
            logging.error(f"ERROR cargando cuenta del tenant: {error}")
            return None
