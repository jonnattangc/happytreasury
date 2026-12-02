import logging
from flask import render_template

from services.transaction_service import TransactionService
from services.llm_service import LLMService
from services.configuration_service import ConfigurationService
from services.notice_service import NoticeService
from services.account_service import AccountService
from services.conciliation_service import ConciliacionService
from services.audit_service import AuditoriaService, TAMANOS_PAGINA


class PageService:

    @staticmethod
    def _pregunta_bienvenida(apoderado: dict | None) -> str:
        """Saludo al LLM usando el/los alumno(s) del apoderado en sesión."""
        nombres = [
            str(alumno.get('nombre', '')).strip()
            for alumno in (apoderado or {}).get('alumnos', [])
            if str(alumno.get('nombre', '')).strip()
        ]
        if not nombres:
            return "hola, ¿cómo va el curso?"
        if len(nombres) > 1:
            return f"hola, como van {', '.join(nombres[:-1])} y {nombres[-1]}"
        return f"hola, como va {nombres[0]}"

    def get_page(self, page_name, data_auth, page=1, machine=None, search=None, tipo=None, per_page=20,
                 apoderado=None):
        logging.info(f"Page Load: {page_name}.html")
        if page_name == "transactions":
            trx_service = TransactionService()
            data_trx = trx_service.get_transacciones(
                page=page, per_page=per_page, data=data_auth, search=search, tipo=tipo
            )
            return render_template(f"{page_name}.html", data=data_trx, search=search, tipo=tipo, per_page=per_page)
        elif page_name == "login":
            return render_template("login.html", data=data_auth)
        elif page_name == "register":
            return render_template("register.html", data=data_auth)
        elif page_name == "profile":
            return render_template("profile.html", data=data_auth)
        elif page_name == "messages":
            tenant_uuid = ConfigurationService.tenant_uid_from_auth(data_auth)
            notices = []
            unread_count = 0
            if tenant_uuid:
                try:
                    notice_service = NoticeService()
                    notices = notice_service.list(tenant_uuid, machine)
                    unread_count = sum(1 for notice in notices if not notice['is_read'])
                except Exception as error:
                    logging.error(f"ERROR cargando avisos: {error}")
            return render_template(
                "messages.html",
                data=data_auth,
                notices=notices,
                unread_count=unread_count,
            )
        elif page_name == "settings":
            tenant_uuid = ConfigurationService.tenant_uid_from_auth(data_auth)
            configuration = {}
            conciliaciones = []
            if tenant_uuid:
                try:
                    configuration = ConfigurationService().get(tenant_uuid, machine)
                except Exception as error:
                    logging.error(f"ERROR cargando configuración: {error}")
                try:
                    conciliaciones = ConciliacionService().listar(tenant_uuid)
                except Exception as error:
                    logging.error(f"ERROR cargando conciliaciones: {error}")
            return render_template(
                "settings.html", data=data_auth, configuration=configuration,
                conciliaciones=conciliaciones,
            )
        elif page_name == "welcome":
            llm_service = LLMService()
            data_trx = llm_service.get_welcome(
                question=self._pregunta_bienvenida(apoderado), data=data_auth, apoderado=apoderado,
            )
            return render_template(
                f"{page_name}.html", texto=data_trx,
                account=AccountService().get_from_auth(data_auth),
            )
        elif page_name == "auditoria":
            # El control de acceso (AUDITORIA_RUTS) se hace en la ruta get_content.
            try:
                datos = AuditoriaService().listar(pagina=page, por_pagina=per_page)
            except Exception as error:
                logging.error(f"ERROR cargando auditoría: {error}")
                datos = {'registros': [], 'pagina': 1, 'por_pagina': AuditoriaService.normalizar_tamano(per_page),
                         'total': 0, 'total_paginas': 1, 'error': True}
            return render_template("auditoria.html", data=datos, tamanos=TAMANOS_PAGINA)
        elif page_name == "chat":
            return render_template("chat.html")
        elif page_name == "logout":
            return render_template("logout.html", data=data_auth)

        return render_template(f"{str(page_name)}.html", data=data_auth)
