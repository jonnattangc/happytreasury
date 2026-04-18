# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running the Application

```bash
# Install dependencies
pip install -r requirements.txt

# Run locally (port argument is required)
python app/server.py 8078

# Run with Docker
docker-compose up
```

## Required Environment Variables

All of the following must be set before the app will function:

| Variable | Purpose |
|---|---|
| `SECRET_KEY_CSRF` | Flask session secret for CSRF protection |
| `CLOUDFLARE_SITE_KEY` | Turnstile public key (rendered in login template) |
| `CLOUDFLARE_SECRET` | Turnstile server-side verification secret |
| `HOST_BD`, `PORT_BD`, `USER_BD`, `PASS_BD`, `SCHEMA_BD` | MySQL connection parameters |
| `AUTH_URL` | Base URL of the external authentication service |
| `AUTH_API_KEY` | API key for the external authentication service |

## Architecture

This is a **Flask security-testing platform** for exercising authentication flows, CAPTCHA integration, and session management.

### Modules

- **`app/server.py`** — Single Flask entry point. Defines all routes, configures CSRF (`Flask-WTF`), CORS (whitelisted to `jonnattan.com`, `jonna.cl`, `jonnattan.cl`), Content-Security-Policy headers, and secure cookie handling.
- **`app/authorizator.py`** — HTTP client that wraps the external JWT/OAuth auth service. Handles login, token validation, and token refresh. Bearer tokens are stored as `HttpOnly; Secure; SameSite=Lax` cookies (`access_token`, `refresh_token`).
- **`app/checker.py`** — System health probe (MySQL, CPU, memory, disk). References a `utils.Banks` import that may be missing.

### Request Flow

```
Browser → Flask route (server.py)
            → Cloudflare Turnstile verification (login)
            → authorizator.py → external AUTH_URL service → JWT cookies set
            → checker.py (health/dashboard data)
```

### Templates & Static Assets

- Jinja2 templates live in `app/templates/` (login, home/dashboard, error pages).
- `app/static/` is currently empty — no frontend build step.

### Auth & Session Pattern

- On login: Turnstile CAPTCHA token verified, then credentials posted to `AUTH_URL`; returned JWTs stored in cookies.
- On protected routes: `access_token` cookie validated against `AUTH_URL`; if expired, refresh is attempted automatically using `refresh_token`.
- CSRF is enabled globally; login and captcha endpoints are explicitly exempted.

## Key Conventions

- **Port**: the server requires `8078` as a CLI argument; Docker exposes `8078:8078`.
- **Code language**: variable names, comments, and some strings are in Spanish.
- **No ORM**: MySQL is accessed directly via `pymysql`; there are no migrations.
- **No test suite or linter** is configured in this repository.
