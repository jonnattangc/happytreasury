# CLAUDE.md - Contexto de Desarrollo

## Perfil del Proyecto
Plataforma de pruebas de seguridad en **Flask** enfocada en flujos de autenticación, CAPTCHA (Turnstile) y gestión de sesiones seguras.

## Comandos de Ejecución y Build
- **Docker (Principal):** `docker-compose up --build`
- **Local:** `python app/server.py 8078` (El argumento del puerto es obligatorio)
- **Dependencias:** `pip install -r requirements.txt`
- **Limpieza de Docker:** `docker system prune -f`

## Variables de Entorno (Requeridas)
Los datos sensibles se manejan vía env vars. Claude debe usar `os.getenv()` y nunca hardcodear valores:
- **Auth:** `AUTH_URL`, `AUTH_API_KEY`, `AUTH_CLIENT_ID`
- **Seguridad:** `SECRET_KEY_CSRF`, `CLOUDFLARE_SITE_KEY`, `CLOUDFLARE_SECRET`
- **Despliegue:** `BASE_PATH` (default `/`)
- **DB (MySQL):** `HOST_BD`, `PORT_BD`, `USER_BD`, `PASS_BD`, `SCHEMA_BD`

## Arquitectura y Estructura
- **`app/server.py`**: Entry point. Configuración de CSRF, CORS y Headers de Seguridad.
- **`app/authorizator.py`**: Lógica de JWT y Cookies (`access_token`, `refresh_token`).
- **`app/checker.py`**: Health checks de sistema y DB.
- **Templates:** Ubicados en `app/templates/` usando Jinja2.
- **Static:** Ubicados en `app/static/`.

## Guía de Estilo y Convenciones
- **Lenguaje:** Código, variables y comentarios en **Español**.
- **Base de Datos:** **NO USAR ORM**. Consultas directas con `pymysql`.
- **Frontend:** Uso estricto de bloques de Jinja2 (`{% block %}`). Al editar HTML, modificar solo el bloque afectado para ahorrar tokens.
- **Seguridad:** Las cookies deben ser siempre `HttpOnly`, `Secure` y `SameSite=Lax`.
- **Docker:** Al sugerir nuevas librerías, indicar siempre la actualización de `requirements.txt`.

## Reglas de Optimización de Tokens (Skills)
1. **Edición Parcial:** Prohibido reescribir archivos completos si el cambio es en una función o bloque HTML específico.
2. **Contexto de Red:** Considerar siempre que el contenedor Docker debe mapear el puerto 8078.
3. **Silencio en Errores:** Para errores de API, responder con JSON compacto.
4. **Resuestas Concisas:** No explicar conceptos básicos de Flask o Docker a menos que se solicite.