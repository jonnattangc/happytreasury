# NEXUSAPP — Plataforma de Pruebas de Seguridad Web

Aplicación web desarrollada en **Flask** para probar y validar aspectos de seguridad en autenticación, gestión de sesiones y protección de endpoints. Implementa un flujo completo de login con verificación CAPTCHA, tokens JWT mediante un servicio externo, y múltiples capas de seguridad (CSRF, CORS, CSP).

---

## Tabla de Contenidos

- [Descripción General](#descripción-general)
- [Arquitectura](#arquitectura)
- [Estructura del Proyecto](#estructura-del-proyecto)
- [Tecnologías](#tecnologías)
- [Variables de Entorno](#variables-de-entorno)
- [Ejecución Local](#ejecución-local)
- [Ejecución con Docker](#ejecución-con-docker)
- [Endpoints](#endpoints)
- [Flujo de Autenticación](#flujo-de-autenticación)
- [Seguridad](#seguridad)
- [Frontend y Plantillas](#frontend-y-plantillas)

---

## Descripción General

NEXUSAPP es un frontend de pruebas que integra:

- **Login con CAPTCHA**: Verificación Cloudflare Turnstile antes de permitir el envío de credenciales.
- **Autenticación JWT externa**: Las credenciales se validan contra un servicio de autorización externo que emite tokens `access_token` y `refresh_token`.
- **Sesión con cookies seguras**: Los tokens se almacenan en cookies `HttpOnly`, `Secure`, `SameSite=Lax`.
- **Refresco automático de token**: Si el `access_token` expira, el sistema intenta renovarlo con el `refresh_token` de forma transparente.
- **Panel de inicio**: Dashboard con sidebar colapsable, navegación dinámica y botón de sincronización con el backend.

---

## Arquitectura

```
Browser
  │
  ▼
Flask App (server.py → factory.py)
  │
  ├── routes/auth.py       ← Login, CAPTCHA, Logout
  ├── routes/main.py       ← Endpoint protegido, manejo de errores
  │
  ├── services/authorizator.py   ← HTTP client del servicio JWT externo
  └── services/checker.py        ← Diagnóstico: BD, CPU, memoria, disco
```

### Flujo de datos

```
[Browser] → POST /home (credenciales + CSRF token)
                │
                ▼
        Authorizator.login()
                │
                ▼
        [Servicio Auth Externo]  →  JWT (access_token + refresh_token)
                │
                ▼
        Cookies seguras seteadas → Render home.html
```

### Application Factory

La aplicación sigue el patrón **Application Factory** de Flask:

| Archivo | Responsabilidad |
|---|---|
| `server.py` | Entry point: configura logging, crea la app, corre el servidor |
| `factory.py` | `create_app()`: inicializa extensiones y registra blueprints |
| `config.py` | Clase `Config` con todas las variables de entorno |
| `extensions.py` | Instancias de `CSRFProtect` y `CORS` (sin app, para evitar imports circulares) |

---

## Estructura del Proyecto

```
secure-test/
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── README.md
├── CLAUDE.md
└── app/
    ├── server.py              # Entry point
    ├── factory.py             # Application Factory (create_app)
    ├── config.py              # Variables de entorno → Config class
    ├── extensions.py          # Instancias de csrf y cors
    │
    ├── routes/
    │   ├── __init__.py
    │   ├── auth.py            # Blueprint: autenticación y sesión
    │   └── main.py            # Blueprint: funcionalidad principal y errores
    │
    ├── services/
    │   ├── __init__.py
    │   ├── authorizator.py    # Cliente HTTP del servicio de autorización externo
    │   └── checker.py         # Health check de base de datos y sistema
    │
    ├── static/
    │   └── css/
    │       ├── base.css       # Variables compartidas y fuente (Plus Jakarta Sans)
    │       ├── home.css       # Estilos del dashboard y sidebar
    │       ├── login.css      # Estilos de la pantalla de login
    │       └── error.css      # Estilos de la página de error
    │
    └── templates/
        ├── base.html          # Plantilla base (herencia Jinja2)
        ├── home.html          # Dashboard — extiende base.html
        ├── login.html         # Login — extiende base.html
        ├── error.html         # Error — extiende base.html
        └── partials/
            └── sidebar.html   # Menú lateral reutilizable ({% include %})
```

---

## Tecnologías

| Componente | Tecnología | Versión |
|---|---|---|
| Lenguaje | Python | 3.14 |
| Framework web | Flask | 3.1.3 |
| Protección CSRF | Flask-WTF | 1.2.2 |
| CORS | flask-cors | 6.0.2 |
| HTTP client | requests | 2.33.1 |
| CAPTCHA | Cloudflare Turnstile | — |
| Base de datos | MySQL | — (vía PyMySQL) |
| Contenedor | Docker (Alpine Linux) | — |
| Fuente | Plus Jakarta Sans | Google Fonts |
| Íconos | Material Symbols | Google Fonts |

---

## Variables de Entorno

Todas las variables se cargan en `config.py` y se distribuyen a través de `app.config`. El archivo de entorno se referencia en `docker-compose.yml` como `../envs/web.env`.

### Seguridad y sesión

| Variable | Descripción | Requerida |
|---|---|---|
| `SECRET_KEY_CSRF` | Clave secreta para firmar sesiones Flask y tokens CSRF | Sí |

### Cloudflare Turnstile (CAPTCHA)

| Variable | Descripción | Requerida |
|---|---|---|
| `CLOUDFLARE_SITE_KEY` | Clave pública del widget Turnstile (renderizada en el HTML) | Sí |
| `CLOUDFLARE_SECRET` | Clave secreta para verificar tokens en el servidor | Sí |

### Servicio de Autorización Externo

| Variable | Descripción | Requerida |
|---|---|---|
| `AUTH_URL` | URL base del servicio JWT externo (ej: `https://auth.ejemplo.com`) | Sí |
| `AUTH_API_KEY` | API key para autenticar las peticiones al servicio externo | Sí |

### Base de Datos MySQL

| Variable | Descripción | Requerida |
|---|---|---|
| `HOST_BD` | Host del servidor MySQL | Para `Checker` |
| `PORT_BD` | Puerto MySQL (ej: `3306`) | Para `Checker` |
| `USER_BD` | Usuario de la base de datos | Para `Checker` |
| `PASS_BD` | Contraseña del usuario | Para `Checker` |
| `SCHEMA_BD` | Nombre del esquema / base de datos | Para `Checker` |

### Ejemplo de archivo `web.env`

```env
SECRET_KEY_CSRF=cambia_esto_por_una_clave_segura_aleatoria

CLOUDFLARE_SITE_KEY=0x4AAAAAAxxxxxxxxxxxxxxxxxxxxx
CLOUDFLARE_SECRET=0x4AAAAAAxxxxxxxxxxxxxxxxxxxxx

AUTH_URL=https://auth.tuservicio.com
AUTH_API_KEY=tu_api_key_aqui

HOST_BD=localhost
PORT_BD=3306
USER_BD=usuario_bd
PASS_BD=password_bd
SCHEMA_BD=nombre_schema
```

---

## Ejecución Local

### Requisitos previos

- Python 3.10+
- pip

### Instalación

```bash
# Clonar el repositorio
git clone <url-del-repo>
cd secure-test

# Instalar dependencias
pip install -r requirements.txt
```

### Configurar variables de entorno

```bash
export SECRET_KEY_CSRF="clave_secreta_segura"
export CLOUDFLARE_SITE_KEY="tu_site_key"
export CLOUDFLARE_SECRET="tu_secret"
export AUTH_URL="https://tu-servicio-auth.com"
export AUTH_API_KEY="tu_api_key"
```

### Iniciar el servidor

El puerto se pasa como argumento posicional obligatorio:

```bash
python app/server.py 8078
```

La aplicación queda disponible en `http://localhost:8078`.

---

## Ejecución con Docker

### Construir la imagen

```bash
docker build -t test:dev .
```

### Usando docker-compose

El `docker-compose.yml` monta `./app` como volumen sobre `/home/jonnattan/app` dentro del contenedor, por lo que los cambios en el código son inmediatos sin reconstruir la imagen.

```bash
# Iniciar el contenedor
docker-compose up -d

# Ver logs en tiempo real
docker-compose logs -f

# Acceder al contenedor e iniciar el servidor
docker exec -it test python server.py 8078
```

> **Nota sobre `command` en docker-compose.yml:** Está configurado como `tail -f` para mantener el contenedor activo durante el desarrollo sin iniciar Flask automáticamente. Para producción, eliminar esa línea y dejar que tome el `CMD` del Dockerfile (`python server.py 8078`).

### Detalles del contenedor

| Parámetro | Valor |
|---|---|
| Imagen base | `python:3.14-alpine` |
| Usuario | `jonnattan` (UID 10100, no root) |
| Puerto expuesto | `8078` |
| Directorio de trabajo | `/home/jonnattan/app` |
| Volumen montado | `./app → /home/jonnattan/app` |
| Variables de entorno | Cargadas desde `../envs/web.env` |

---

## Endpoints

### Autenticación (`routes/auth.py`)

| Método | Ruta | Descripción | CSRF |
|---|---|---|---|
| `GET` | `/` | Página de login | Exento |
| `POST` | `/home` | Procesa las credenciales y crea la sesión | Requerido |
| `POST` | `/login/captcha` | Verifica el token de Cloudflare Turnstile | Exento |
| `GET` | `/logout` | Cierra la sesión y limpia las cookies | Exento |

### Principal (`routes/main.py`)

| Método | Ruta | Descripción | CSRF |
|---|---|---|---|
| `POST` | `/intranet` | Valida el token activo y refresca si expiró | Exento |

### Archivos estáticos

Flask sirve automáticamente los archivos en `app/static/` bajo la ruta `/static/`:

```
/static/css/base.css
/static/css/home.css
/static/css/login.css
/static/css/error.css
```

---

## Flujo de Autenticación

### Login paso a paso

```
1. GET /
   └── Renderiza login.html con el widget de Turnstile

2. Cloudflare Turnstile ejecuta el challenge en el navegador
   └── Al completarse, llama a verifyCallback(token)

3. POST /login/captcha  { token: "..." }
   └── Servidor verifica el token contra Cloudflare siteverify API
   └── Si válido → habilita el botón "Acceder al Sistema"

4. POST /home  { username, password, csrf_token }
   └── Authorizator.login() envía credenciales al servicio externo
   └── Servicio externo devuelve { access_token, refresh_token, expires_in, user, client }
   └── Cookies access_token y refresh_token seteadas (HttpOnly, Secure, SameSite=Lax)
   └── Render home.html con name y role del usuario
```

### Refresco de token

```
1. POST /intranet  (botón "Sincronizar Sistemas")
   └── Authorizator.validate() envía el access_token al servicio externo

2. Si respuesta 200 → retorna datos al frontend

3. Si respuesta 401 (token expirado):
   └── Authorizator intenta GET /refresh con el refresh_token
   └── Si refresh exitoso → nuevas cookies seteadas, home.html re-renderizado
   └── Si refresh falla → retorna error al frontend (409)
```

### Logout

```
1. GET /logout
   └── Authorizator.logout() envía DELETE al servicio externo con el access_token
   └── Cookies access_token y refresh_token eliminadas (max_age=0)
   └── Redirige a login con mensaje de confirmación
```

---

## Seguridad

### Capas de protección activas

| Mecanismo | Implementación | Alcance |
|---|---|---|
| **CSRF** | Flask-WTF `CSRFProtect` | Global — token requerido en todos los formularios POST |
| **CORS** | flask-cors | Restringido a los dominios autorizados listados en `Config` |
| **CSP** | Header `Content-Security-Policy` | Todas las respuestas, aplicado en `@app.after_request` |
| **Cookies seguras** | `HttpOnly`, `Secure`, `SameSite=Lax` | Tokens `access_token` y `refresh_token` |
| **CAPTCHA** | Cloudflare Turnstile | Verificación previa al envío del formulario de login |
| **Usuario no-root** | UID 10100 en contenedor | Reduce la superficie de ataque en Docker |

### Dominios CORS autorizados

```
https://dev.jonnattan.com
https://api.jonnattan.cl  /  https://www.jonna.cl  /  https://api.jonna.cl
https://www.jonnattan.cl  /  https://docs.jonna.cl / https://docs.jonnattan.cl
```

### Content Security Policy

```
default-src     'self'
script-src      'self' challenges.cloudflare.com static.cloudflareinsights.com
script-src-elem 'self' 'unsafe-inline' challenges.cloudflare.com static.cloudflareinsights.com
frame-src       'self' challenges.cloudflare.com
style-src       'self' 'unsafe-inline' fonts.googleapis.com
connect-src     'self' cloudflareinsights.com
font-src        'self' fonts.gstatic.com
```

### Manejo de errores de sesión

| Error | Comportamiento |
|---|---|
| `CSRFError` | Limpia cookies, redirige al login con mensaje "sesión expirada" |
| `404 Not Found` | Renderiza `error.html` |
| `500 Internal Server Error` | Renderiza `error.html` |

---

## Frontend y Plantillas

### Herencia de plantillas

```
base.html
├── home.html    ({% extends %} + {% include "partials/sidebar.html" %})
├── login.html   ({% extends %})
└── error.html   ({% extends %})
```

### Bloques disponibles en `base.html`

| Bloque | Propósito |
|---|---|
| `{% block title %}` | Título de la pestaña del navegador |
| `{% block extra_head %}` | Tags adicionales en `<head>` (preconnect, meta, etc.) |
| `{% block extra_css %}` | Hojas de estilo específicas de cada página |
| `{% block body %}` | Contenido principal del `<body>` |
| `{% block scripts %}` | Scripts al final del `<body>` |

### CSS modular

| Archivo | Contenido |
|---|---|
| `base.css` | Variables CSS (`--primary`, `--primary-hover`, `--text-muted`), fuente Plus Jakarta Sans, `box-sizing` |
| `home.css` | Layout del dashboard, sidebar colapsable, navegación, avatar, animación `spinning` |
| `login.css` | Card de login con glassmorphism, inputs, alertas de error y éxito |
| `error.css` | Página de error con gradiente púrpura |

### Sidebar como componente separado

El menú lateral vive en `templates/partials/sidebar.html` y se incluye en `home.html` con:

```jinja
{% include "partials/sidebar.html" %}
```

Al usar `{% include %}`, el partial hereda automáticamente el contexto de la plantilla padre, por lo que `{{ name }}` y `{{ role }}` se resuelven con los valores pasados desde la ruta `/home`.

Para agregar o modificar ítems del menú, editar únicamente `sidebar.html`:

```html
<div class="nav-item" data-view="nuevo-modulo">
  <span class="material-symbols-outlined">icono</span>
  <span class="nav-text">Nuevo Módulo</span>
</div>
```

La navegación es **dinámica en el cliente**: cada ítem del menú carga contenido en `#dynamic-container` mediante JavaScript, sin recargar la página.
