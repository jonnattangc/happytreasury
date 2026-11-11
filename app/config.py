import os


class Config:
    DEBUG = True
    TESTING = False

    SECRET_KEY: str = os.environ.get('SECRET_KEY_CSRF')
    CF_SECRET: str = os.environ.get('CLOUDFLARE_SECRET')
    CF_SITE_KEY: str = os.environ.get('CLOUDFLARE_SITE_KEY')
    BASE_PATH: str = os.environ.get('BASE_PATH', '/')
    # Límite de subida (cartolas PDF de conciliación).
    MAX_CONTENT_LENGTH: int = int(os.environ.get('CONCILIACION_MAX_MB', 10)) * 1024 * 1024

    CORS_ORIGINS: list = [
        "https://dev.jonnattan.com",
        "https://api.jonnattan.cl",
        "https://www.jonna.cl",
        "https://www.jonnattan.cl",
        "https://api.jonna.cl",
        "https://docs.jonna.cl",
        "https://docs.jonnattan.cl",
        "https://www.jonnatech.cl",
    ]

    CSP_POLICY: str = (
        "default-src 'self'; "
        "script-src 'self' https://challenges.cloudflare.com https://static.cloudflareinsights.com; "
        "script-src-elem 'self' 'unsafe-inline' https://challenges.cloudflare.com https://static.cloudflareinsights.com; "
        "frame-src 'self' https://challenges.cloudflare.com https://docs.google.com;"
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "connect-src 'self' https://cloudflareinsights.com; "
        "font-src 'self' https://fonts.gstatic.com;"
    )
