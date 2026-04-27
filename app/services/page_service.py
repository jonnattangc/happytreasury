import logging
import os
import time
import pymysql.cursors
from datetime import datetime
from flask import Blueprint, render_template, make_response, request, jsonify
from services.transaction_service import TransactionService
from services.llm_service import LLMService

class PageService:
    db = None

    def __init__(self):
        try:
            host: str = os.environ.get('HOST_BD')
            port: int = int(os.environ.get('PORT_BD', -1))
            user_bd: str = os.environ.get('USER_BD')
            pass_bd: str = os.environ.get('PASS_BD')
            eschema: str = os.environ.get('SCHEMA_BD')

            self.db = pymysql.connect(
                host=host, port=port, user=user_bd, password=pass_bd,
                database=eschema, cursorclass=pymysql.cursors.DictCursor,
            )
        except Exception as e:
            logging.error(f"ERROR BD: {e}")
            self.db = None

    def __del__(self):
        if self.db is not None:
            self.db.close()

    def get_page(self, page_name, data_auth, page=1):
        logging.info(f"Page Load: {page_name}.html")
        if page_name == "transactions":
            trx_service = TransactionService()
            data_trx = trx_service.get_transacciones(page=page, per_page=10, data=data_auth)
            del trx_service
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
            del llm_service
            return render_template(f"{page_name}.html", texto=data_trx)
        elif page_name == "logout":
            return render_template("logout.html", data=data_auth)

        return render_template(f"{str(page_name)}.html", data=data_auth)
        