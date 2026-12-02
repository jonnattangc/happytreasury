# CLAUDE.md - Contexto de Desarrollo

## Perfil del Proyecto
Plataforma de pruebas de seguridad en **Flask** enfocada en flujos de autenticación, CAPTCHA (Turnstile) y gestión de sesiones seguras.

## Comandos de Ejecución y Build
- **Docker (Principal):** `docker-compose up --build`
- **Local:** `python app/server.py 8078` (El argumento del puerto es obligatorio)
- **Dependencias:** `pip install -r requirements.txt`
- **Limpieza de Docker:** `docker system prune -f`
- **Migraciones BD (Liquibase):** `docker compose -f docker-compose.liquibase.yml run --rm liquibase` (changelogs YAML en `db/changelog/changes/`)

## Variables de Entorno (Requeridas)
Los datos sensibles se manejan vía env vars. Claude debe usar `os.getenv()` y nunca hardcodear valores:
- **Auth:** `AUTH_URL`, `AUTH_API_KEY`, `AUTH_CLIENT_ID`, `AUTH_TERCERO_USER` (usuario compartido de sec-api con el que entran los apoderados), `SCHEMA_GRAL_BD` (default `gral-purpose`), `AUDITORIA_RUTS` (RUTs separados por coma que ven la auditoría; default `15.173.808-7`)
- **Seguridad:** `SECRET_KEY_CSRF`, `CLOUDFLARE_SITE_KEY`, `CLOUDFLARE_SECRET`
- **Despliegue:** `BASE_PATH` (default `/`)
- **DB (MySQL):** `HOST_BD`, `PORT_BD`, `USER_BD`, `PASS_BD`, `SCHEMA_BD`
- **Conciliación:** `CLAVE_MAESTRA_CONCILIACION`, `S3_BUCKET_CONCILIACION`, `S3_PREFIX_CONCILIACION` (default `happytreasury/contiliacionesfiles`), `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `S3_ENDPOINT_URL` (opcional), `KAFKA_BOOTSTRAP_SERVERS`, `KAFKA_TOPIC_PREFIX` (default `happytreasury`), opcionales `KAFKA_TOPIC_<TIPO>` (ej. `KAFKA_TOPIC_CONCILIAR`), `KAFKA_SECURITY_PROTOCOL`, `KAFKA_SASL_*`, `KAFKA_TIMEOUT_SEG`, `CONCILIACION_WORKERS`, `CONCILIACION_MAX_MB`

## Arquitectura y Estructura
- **`app/server.py`**: Entry point. Configuración de CSRF, CORS y Headers de Seguridad.
- **`app/authorizator.py`**: Lógica de JWT y Cookies (`access_token`, `refresh_token`).
- **Login de apoderados** (`app/services/apoderado_service.py`): el formulario pide RUT + clave. El RUT debe existir en `` `gral-purpose`.user `` con `user_type` 3 (papá) o 2 (mamá); `hijo` → `user.id` del alumno (`user_type` 1), una fila por hijo. Si existe, se hace login en sec-api con `AUTH_TERCERO_USER` y la clave escrita. Los datos del apoderado (rut, nombre, parentesco, alumnos) viajan en la cookie firmada `apoderado`; leerlos con `ApoderadoService.desde_request(request)`.
- **Auditoría** (`app/services/audit_service.py`, tabla `happytreasury.audit_log`): ingresos/salidas se registran en `routes/auth.py`; navegación (`get_content`) y acciones vía `after_request` en `factory.py` según el mapa `ACCIONES` (agregar ahí los endpoints nuevos que deban auditarse). La página `auditoria` solo la ven los RUT de `AUDITORIA_RUTS` (403 al resto).
- **`app/checker.py`**: Health checks de sistema y DB.
- **Templates:** Ubicados en `app/templates/` usando Jinja2.
- **Static:** Ubicados en `app/static/`.
- **`conciliador/`**: programa independiente (contenedor propio, `conciliador/docker-compose.yml`) que consume `<prefijo>.conciliar`, lee la cartola PDF desde S3 (parsers enchufables en `conciliador/app/parsers/`) y marca `Trx.reconciliation_status`. Matching: con hora y RUT → monto + RUT + fecha/hora ±`CONCILIACION_TOLERANCIA_MIN`; sin ellos (ej. Tenpo) → monto + fecha (+`CONCILIACION_DIAS_SIN_HORA`) + nombre igual (minúsculas, sin espacios ni caracteres raros en ambos lados); si no hay exacto, Levenshtein ≥ `CONCILIACION_SIMILITUD_NOMBRE` (0.9). La dirección siempre la define `Trx.trx_type`. Las enviadas tienen `name_origen = "Tenpo"` (nunca vacío): concilian por monto + fecha (empate → manda `date_trx`, no el orden del PDF). Al conciliar, `name_origen` queda igual al nombre de la cartola (depositante o destinatario, reemplazando "Tenpo"). `Trx.md5sum` identifica cada movimiento. `Trx.reconciliation_id` guarda la conciliación que la marcó (el modal de detalle muestra fecha, archivo y link `GET /conciliaciones/<id>/archivo`, URL S3 firmada de 5 min). "Ganancia diaria" no se concilia: el parser la entrega con `categoria=GANANCIA` y el conciliador la suma en **una Trx por mes** (`trx_type='ganancia'`, ya conciliada, `md5sum = md5('ganancia:<client_id>:<aaaa-mm>')`, detalle por día en `metadata.dias`, así reprocesar no duplica); omite los días ≤ la Trx `trx_type='apertura'` (saldo de apertura, changeset 006). Relleno de cartolas ya procesadas: `python reprocesar.py --solo-ganancias <id> [...]`. En la app, `apertura` y `ganancia` no cuentan como recibidas pero sí suman al saldo (`TransactionService.get_resumen`). Las fechas dd/mm toman el año del "Hasta" del período (cartola de diciembre emitida en enero). No commitear cartolas reales (`conciliador/*.pdf` en `.gitignore`). Tests con `unittest` en `conciliador/tests/`.
- **Kafka:** un tópico dedicado por tipo de procesamiento (`<KAFKA_TOPIC_PREFIX>.<tipo>`, ej. `happytreasury.conciliar`). Publicar siempre vía `app/services/kafka_service.py` (`publicar(tipo, clave, mensaje)`); los tipos nuevos se agregan a `TIPOS_PROCESAMIENTO`.

## Guía de Estilo y Convenciones
- **Lenguaje:** Código, variables y comentarios en **Español**.
- **Base de Datos:** **NO USAR ORM**. Consultas directas con `pymysql`. Cambios de esquema solo vía Liquibase; nombres de tablas/columnas en inglés.
- **Frontend:** Uso estricto de bloques de Jinja2 (`{% block %}`). Al editar HTML, modificar solo el bloque afectado para ahorrar tokens.
- **Seguridad:** Las cookies deben ser siempre `HttpOnly`, `Secure` y `SameSite=Lax`.
- **Docker:** Al sugerir nuevas librerías, indicar siempre la actualización de `requirements.txt`.

## Reglas de Optimización de Tokens (Skills)
1. **Edición Parcial:** Prohibido reescribir archivos completos si el cambio es en una función o bloque HTML específico.
2. **Contexto de Red:** Considerar siempre que el contenedor Docker debe mapear el puerto 8078.
3. **Silencio en Errores:** Para errores de API, responder con JSON compacto.
4. **Resuestas Concisas:** No explicar conceptos básicos de Flask o Docker a menos que se solicite.