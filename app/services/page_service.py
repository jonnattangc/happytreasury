import logging
from flask import render_template

from services.transaction_service import TransactionService
from services.llm_service import LLMService


class PageService:

    def get_page(self, page_name, data_auth, page=1):
        logging.info(f"Page Load: {page_name}.html")
        if page_name == "transactions":
            trx_service = TransactionService()
            data_trx = trx_service.get_transacciones(page=page, per_page=10, data=data_auth)
            return render_template(f"{page_name}.html", data=data_trx)
        elif page_name == "login":
            return render_template("login.html", data=data_auth)
        elif page_name == "register":
            return render_template("register.html", data=data_auth)
        elif page_name == "profile":
            return render_template("profile.html", data=data_auth)
        elif page_name == "welcome":
            llm_service = LLMService()
            data_trx = llm_service.get_welcome(question="hola, como va renato", data=data_auth)
            return render_template(f"{page_name}.html", texto=data_trx)
        elif page_name == "logout":
            return render_template("logout.html", data=data_auth)

        return render_template(f"{str(page_name)}.html", data=data_auth)
