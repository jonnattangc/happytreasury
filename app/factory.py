from flask import Flask

from config import Config
from extensions import csrf, cors


def create_app() -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)

    # Inicializar extensiones
    csrf.init_app(app)
    cors.init_app(app, origins=app.config['CORS_ORIGINS'])

    # Registrar blueprints (dentro de create_app para evitar imports circulares)
    from routes.auth import auth_bp
    from routes.main import main_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)

    # CSP en todas las respuestas
    @app.after_request
    def add_security_headers(response):
        response.headers['Content-Security-Policy'] = app.config['CSP_POLICY']
        return response

    return app
