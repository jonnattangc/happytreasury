#!/usr/bin/python
import logging
import sys

FORMAT = '%(asctime)s %(levelname)s : %(message)s'
root = logging.getLogger()
root.setLevel(logging.INFO)
handler = logging.StreamHandler(sys.stdout)
handler.setLevel(logging.INFO)
handler.setFormatter(logging.Formatter(FORMAT))
root.addHandler(handler)

logger = logging.getLogger('HTTP')

from factory import create_app

# Instancia a nivel de módulo para compatibilidad con servidores WSGI (gunicorn, etc.)
app = create_app()

if __name__ == '__main__':
    if len(sys.argv) < 2:
        logger.error("Se requiere el puerto como parametro")
        sys.exit(0)
    try:
        port = int(sys.argv[1])
        logger.info(f"Server listen at: {port}")
        app.run(host='0.0.0.0', port=port, debug=False)
    except Exception as e:
        logger.error(f"ERROR MAIN: {e}")
    logger.info("PROGRAM FINISH")
