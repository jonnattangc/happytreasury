# 💰 Tesorería Feliz (happytreasury)

Sistema web de **tesorería de un curso escolar**. Los apoderados entran con su RUT y ven en qué está la plata del curso: saldo de la cuenta, movimientos (aportes recibidos y pagos enviados), avisos y un chat con un asistente que hace de "tesorero". El tesorero sube las cartolas del banco y un proceso aparte (`conciliador/`) concilia automáticamente cada movimiento de la cartola contra los registrados en el sistema.

---

## Funcionalidades

| Sección (menú) | Qué hace |
|---|---|
| **Bienvenida** | Saludo generado por un LLM según el/los alumno(s) del apoderado, más la tarjeta de la cuenta. |
| **Movimientos** | Listado paginado de transacciones (`Trx`) con búsqueda, filtro por tipo (recibidas/enviadas), estado de conciliación y detalle con link a la cartola que la concilió. |
| **Planilla** | Resumen: saldo, totales recibidos/enviados (histórico, hoy, 7 y 30 días), última transferencia recibida, ganancia diaria acumulada y estimada. |
| **Avisos** | Avisos por tenant/navegador con contador de no leídos. |
| **Chat** *(experimental)* | Preguntas al asistente LLM con el contexto del curso y del apoderado ("¿cómo va mi hijo?"). |
| **Ajustes** | Configuración por navegador y **conciliación**: subir la cartola PDF (protegido por clave maestra) y ver el historial de conciliaciones. |
| **Auditoría** | Registro de ingresos, salidas, navegación y acciones. Visible solo para los RUT de `AUDITORIA_RUTS` (al resto, 403). |

### Ingreso de apoderados

1. El formulario pide **RUT + clave** y valida un CAPTCHA de Cloudflare Turnstile.
2. El RUT debe existir en `` `gral-purpose`.user `` como papá (`user_type` 3) o mamá (`user_type` 2); sus hijos se obtienen por la columna `hijo`.
3. Si existe, se hace login contra el servicio de autenticación (sec-api) con el usuario compartido `AUTH_TERCERO_USER` y la clave escrita.
4. La sesión queda en cookies `HttpOnly`, `Secure`, `SameSite=Lax` (`access_token`, `refresh_token` y `apoderado`, firmada, con rut, nombre, parentesco y alumnos).

### Saldo

`saldo = apertura + recibidas + ganancias − enviadas`

- `apertura` (`trx_type='apertura'`): saldo inicial de la cuenta.
- `ganancia` (`trx_type='ganancia'`): "Ganancia diaria" de la cuenta (Tenpo), una Trx por mes generada por el conciliador.

Ninguna de las dos se cuenta como "recibida", pero ambas suman al saldo.

---

## Arquitectura

```
                 ┌────────────── navegador (apoderado / tesorero) ──────────────┐
                 │                                                               │
                 ▼                                                               │
        ┌─────────────────┐   login    ┌──────────┐                              │
        │  app/ (Flask)   │──────────▶ │ sec-api  │                              │
        │  web-happy-     │            └──────────┘                              │
        │  treasury       │── chat ──▶ LLM                                       │
        └───┬─────┬───────┘                                                      │
   MySQL ◀──┘     │ sube cartola PDF ──▶ S3                                      │
     ▲            └─ publica ──▶ Kafka: happytreasury.conciliar                  │
     │                                   │                                       │
     │            ┌──────────────────────▼─┐                                     │
     └────────────│ conciliador/ (consumer)│── lee PDF desde S3                  │
   marca Trx      └────────────────────────┘                                     │
```

```
app/
├── server.py            ← entry point (puerto por argumento)
├── factory.py           ← create_app, headers de seguridad, auditoría after_request
├── routes/              ← auth.py (login/logout/captcha), main.py (páginas y API)
├── services/            ← apoderados, transacciones, conciliación, kafka, LLM, auditoría…
├── templates/           ← Jinja2 (home.html + una plantilla por sección)
├── static/
└── tests/               ← unittest
conciliador/             ← consumer Kafka independiente (contenedor propio)
db/changelog/            ← migraciones Liquibase (YAML)
scripts/                 ← SQL históricos de creación/migración de tablas
```

### Endpoints principales

| Método | Ruta | Descripción |
|---|---|---|
| `GET/POST` | `/` | Formulario de login / autenticación |
| `POST` | `/login/captcha` | Validación Turnstile |
| `GET` | `/logout` | Cierra sesión |
| `POST` | `/intranet` | Shell de la aplicación (home) |
| `GET` | `/get_content/<pagina>` | HTML de cada sección |
| `GET/PUT` | `/configuration` | Configuración del tenant y navegador |
| `GET` | `/notices` · `PUT /notices/read-all` · `PUT /notices/<id>/read` | Avisos |
| `GET` | `/transactions/summary` | Resumen/saldo en JSON |
| `POST` | `/chat` | Pregunta al asistente |
| `POST` | `/conciliaciones` | Sube cartola PDF y encola la conciliación |
| `GET` | `/conciliaciones/<id>/archivo` · `/conciliaciones/<id>/ver` | URL S3 firmada (5 min) de la cartola |
| `POST` | `/auditoria/evento` | Registra un evento de auditoría desde el front |

---

## Puesta en marcha

### Docker (principal)

```bash
docker-compose up --build
```

Las variables se leen de `../envs/happytreasury.env`. El contenedor expone el puerto indicado al levantar `server.py`.

### Local

```bash
pip install -r requirements.txt
python app/server.py 8078      # el puerto es obligatorio
```

### Migraciones de base de datos (Liquibase)

```bash
docker compose -f docker-compose.liquibase.yml run --rm liquibase
```

Los changesets están en `db/changelog/changes/`. Todo cambio de esquema se hace por esta vía (sin ORM; consultas directas con `pymysql`).

### Tests

```bash
cd app && python -m unittest discover -s tests -t .
cd conciliador && python -m unittest discover -s tests -t .
```

---

## Variables de entorno

| Grupo | Variables |
|---|---|
| **Autenticación** | `AUTH_URL`, `AUTH_API_KEY`, `AUTH_CLIENT_ID`, `AUTH_TERCERO_USER`, `SCHEMA_GRAL_BD` (default `gral-purpose`), `AUDITORIA_RUTS` (RUTs separados por coma) |
| **Seguridad / sesión** | `SECRET_KEY_CSRF`, `CLOUDFLARE_SITE_KEY`, `CLOUDFLARE_SECRET`, `AES_KEY`, `SESSION_EXPIRED_SEC`, `DELTA_SEC`, `MACHINE_COOKIE_MAX_AGE` |
| **Despliegue** | `BASE_PATH` (default `/`) |
| **Base de datos (MySQL)** | `HOST_BD`, `PORT_BD`, `USER_BD`, `PASS_BD`, `SCHEMA_BD` |
| **Transacciones** | `TRX_CLIENT_ID`, `TIMEZONE_TRX` (default `America/Santiago`), `TRX_TIPO_APERTURA`, `TRX_TIPO_GANANCIA` |
| **LLM (chat/bienvenida)** | `LLM_URL`, `LLM_API_KEY`, `LLM_AES_KEY`, `LLM_NAME`, `LLM_MODEL` |
| **Conciliación (S3)** | `CLAVE_MAESTRA_CONCILIACION`, `S3_BUCKET_CONCILIACION`, `S3_PREFIX_CONCILIACION` (default `happytreasury/contiliacionesfiles`), `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `S3_ENDPOINT_URL` (opcional, MinIO), `CONCILIACION_WORKERS` (2), `CONCILIACION_MAX_MB` (10) |
| **Kafka** | `KAFKA_BOOTSTRAP_SERVERS`, `KAFKA_TOPIC_PREFIX` (default `happytreasury`), `KAFKA_TOPIC_<TIPO>` (ej. `KAFKA_TOPIC_CONCILIAR`), `KAFKA_SECURITY_PROTOCOL`, `KAFKA_SASL_MECHANISM`, `KAFKA_SASL_USERNAME`, `KAFKA_SASL_PASSWORD`, `KAFKA_TIMEOUT_SEG` (15) |

Kafka usa un tópico por tipo de procesamiento: `<KAFKA_TOPIC_PREFIX>.<tipo>` (hoy `happytreasury.conciliar`). Se publica siempre vía `app/services/kafka_service.py`.

---

## Conciliador

Programa independiente en `conciliador/` con su propio contenedor:

```bash
cd conciliador && docker compose up -d --build
```

Consume `happytreasury.conciliar`, descarga la cartola PDF desde S3 (parsers en `conciliador/app/parsers/`) y marca `Trx.reconciliation_status = 'reconciled'` y `Trx.reconciliation_id`. El resumen queda en `reconciliations.result`. Cada `Trx` se identifica por `md5sum`. La dirección (cargo/abono) siempre la define `Trx.trx_type`.

**Reglas de matching**

- **Con hora y RUT:** monto + RUT + fecha/hora (± `CONCILIACION_TOLERANCIA_MIN`, 5 min).
- **Sin hora ni RUT (ej. Tenpo):** monto + fecha (mismo día o hasta `CONCILIACION_DIAS_SIN_HORA` después) + nombre igual, comparado en minúsculas, sin espacios ni caracteres raros. Si no hay exacto, se acepta similitud Levenshtein ≥ `CONCILIACION_SIMILITUD_NOMBRE` (0.9).
- **Enviadas** (`name_origen = "Tenpo"`): monto + fecha; si hay empate manda `date_trx`, no el orden del PDF.
- Al conciliar, `Trx.name_origen` queda igual al nombre de la cartola (depositante o destinatario).
- Las fechas dd/mm toman el año del "Hasta" del período de la cartola.

**Ganancia diaria:** no se concilia. Se suma en **una Trx por mes** (`trx_type='ganancia'`, ya conciliada, detalle por día en `metadata.dias`), idempotente al reprocesar. Se omiten los días anteriores o iguales a la Trx de apertura.

**Variables propias (opcionales):** `KAFKA_GROUP_ID_CONCILIADOR` (`conciliador`), `CONCILIACION_TOLERANCIA_MIN` (5), `CONCILIACION_DIAS_SIN_HORA` (1), `CONCILIACION_SIMILITUD_NOMBRE` (0.9), `CONCILIACION_NOMBRE_ENVIADA` (`tenpo`), `CONCILIACION_NOMBRE_GANANCIA` (`Ganancia diaria`), `CONCILIACION_MAX_INTENTOS` (3), `LOG_LEVEL`. Usa además las variables de BD, S3 y Kafka de la app.

**Diagnóstico y reproceso:** el log muestra una línea por movimiento y, para los no conciliados, las Trx candidatas (mismo monto, ±3 días) con el motivo del descarte.

```bash
docker exec conciliador-happytreasury python reprocesar.py <id_conciliacion>
docker exec -e LOG_LEVEL=DEBUG conciliador-happytreasury python reprocesar.py <id_conciliacion>
docker exec conciliador-happytreasury python reprocesar.py --solo-ganancias <id> [...]
```

> No commitear cartolas reales (`conciliador/*.pdf` está en `.gitignore`).

---

**Autor:** Jonnattan Griffiths · **Licencia:** ver `LICENSE`
