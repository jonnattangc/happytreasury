# 🔐 Plataforma de Pruebas de Seguridad

Una aplicación web moderna y segura para probar sistemas de login, autenticación y protección contra accesos no autorizados.

---

## ¿Qué es esta aplicación?

Es un sistema de prueba que funciona como un **sitio web seguro** donde puedes:

- ✅ Iniciar sesión con usuario y contraseña
- ✅ Demostrar que eres humano (no un robot)
- ✅ Acceder a un panel de usuario personalizado
- ✅ Ver cómo funciona la seguridad moderna en internet

**Ideal para:** Aprender cómo se protegen las aplicaciones web contra accesos no autorizados.

---

## Primeros pasos

### Paso 1: Instalar dependencias

Abre una terminal y ejecuta:

```bash
pip install -r requirements.txt
```

### Paso 2: Configurar valores necesarios

Copia los siguientes comandos en tu terminal (reemplaza con tus valores reales):

```bash
export SECRET_KEY_CSRF="tu_clave_secreta_aqui"
export CLOUDFLARE_SITE_KEY="tu_clave_publica"
export CLOUDFLARE_SECRET="tu_clave_privada"
export AUTH_URL="https://tu-servicio-autenticacion.com"
export AUTH_API_KEY="tu_api_key"
export HOST_BD="localhost"
export PORT_BD="3306"
export USER_BD="usuario_bd"
export PASS_BD="contraseña_bd"
export SCHEMA_BD="nombre_base_datos"
```

### Paso 3: Inicia la aplicación

```bash
python app/server.py 8078
```

Abre tu navegador en: **http://localhost:8078**

---

## Cómo usar la aplicación

### En la página de login (Acceso)

1. **Ingresa tu usuario** en el campo de "Usuario"
2. **Ingresa tu contraseña** en el campo de "Contraseña"
3. **Completa la verificación** (CAPTCHA) - confirma que eres humano
4. **Haz clic en "Acceder"** para entrar al sistema

### En el panel principal (Home)

Una vez dentro, verás:

- **Menú lateral verde** - navegación por diferentes secciones
- **Tu perfil** - información de tu cuenta
- **Botón Sincronizar** - actualiza tus datos
- **Botón Salir** - cierra tu sesión de forma segura

---

## ¿Qué significa cada cosa?

### Login
El acceso a una aplicación. Ingresas tu usuario y contraseña para probar que eres quien dices ser.

### Contraseña
Tu clave secreta. ¡Nunca la compartas con nadie!

### CAPTCHA
Una prueba que confirma que eres humano, no un robot tratando de acceder sin permiso.

### Sesión
Tu conexión activa en la aplicación. Se cierra cuando haces logout o después de cierto tiempo sin actividad.

### Token
Un "pase" temporal que te permite acceder a funciones protegidas. Se renueva automáticamente si expira.

---

## Características de seguridad

La aplicación incluye varias protecciones para mantenerla segura:

🟢 **Formularios protegidos** - Los datos que envías están cifrados
🟢 **Verificación de identidad** - Solo tú puedes acceder con tu contraseña
🟢 **Cookies seguras** - Tu sesión se mantiene protegida
🟢 **Validación de cambios** - Se detectan intentos de modificación no autorizados
🟢 **Limpieza de sesión** - Al salir, todo se limpia correctamente

---

## Estructura de la aplicación

```
📁 app/
├── 📄 server.py          ← Programa principal
├── 📁 routes/            ← Páginas y funcionalidad
├── 📁 services/          ← Sistemas de autenticación
├── 📁 templates/         ← Páginas HTML
└── 📁 static/
    └── css/              ← Estilos y colores (verde claro)
```

---

## Colores de la aplicación

Hemos actualizado el diseño con una paleta moderna:

- 🟢 **Verde (#10b981)** - Botones y elementos principales
- 🌊 **Turquesa (#06b6d4)** - Detalles y acentos
- ⚪ **Blanco y gris claro** - Fondos
- 🔴 **Rojo suave** - Alertas y errores

Todo el diseño es **limpio, moderno y fácil de leer**.

---

## Usando Docker (Opcional)

Si prefieres usar Docker (para no instalar nada en tu computadora):

```bash
# Construir la imagen
docker build -t secure-test:dev .

# Ejecutar
docker-compose up

# Acceder al contenedor
docker exec -it test python app/server.py 8078
```

Luego accede a: **http://localhost:8078**

---

## Solución de problemas

### "¿Qué hago si veo un error?"

| Error | Solución |
|-------|----------|
| **Página no encontrada (404)** | Verifica que escribiste bien la dirección |
| **Error del servidor (500)** | Reinicia la aplicación: `Ctrl+C` y ejecuta nuevamente |
| **No puedo conectar** | Asegúrate que la app esté corriendo (`python app/server.py 8078`) |
| **Olvido de credenciales** | Contacta al administrador del sistema |

### "¿Cómo reinicio la aplicación?"

Presiona `Ctrl+C` en la terminal donde está corriendo, luego ejecuta:

```bash
python app/server.py 8078
```

---

## Variables de entorno explicadas

Estos son los valores que necesitas configurar:

| Valor | ¿Qué es? |
|-------|----------|
| `SECRET_KEY_CSRF` | Clave secreta para proteger formularios |
| `CLOUDFLARE_SITE_KEY` | Clave pública para el sistema de verificación |
| `CLOUDFLARE_SECRET` | Clave privada del sistema de verificación |
| `AUTH_URL` | Dirección donde se verifica tu usuario |
| `AUTH_API_KEY` | Clave para comunicarse con el servicio |
| `HOST_BD`, `PORT_BD`, `USER_BD`, `PASS_BD`, `SCHEMA_BD` | Datos de conexión a la base de datos |
| `MACHINE_COOKIE_MAX_AGE` | Duración de la identidad del navegador en segundos (opcional) |

La configuración de cada tenant se almacena en MySQL en la base de datos
`happytreasury`, tabla `configuration`, usando `(tenant_uid, machine_hash)` como
clave única. `machine` contiene en JSON un identificador aleatorio persistente
del navegador y metadatos del dispositivo; `data` contiene la configuración y
`version` controla sus versiones. Para instalaciones existentes, ejecuta una
vez `scripts/migrate_configuration_machine.sql` antes de desplegar la nueva
versión. Las filas anteriores quedan como configuración inicial para cada
navegador nuevo.

- `GET /configuration`: devuelve la configuración del tenant y navegador autenticados.
- `PUT /configuration`: guarda `{"configuration": {...}}` para ese tenant y navegador; requiere rol administrador.

Los avisos se almacenan en `happytreasury.notices`, también aislados por
`tenant_uid` y `machine_hash`. `GET /notices` devuelve la tabla de avisos y su
contador de pendientes; `PUT /notices/read-all` marca como leídos todos los
avisos de la máquina actual.

---

## ¿Necesitas ayuda?

1. **Lee esta documentación** - Probablemente aquí esté la respuesta
2. **Contacta al administrador** - Si algo no funciona correctamente
3. **Revisa los logs** - La terminal muestra mensajes útiles

---

## Información adicional

- **Autor**: Jonnattan Griffiths
- **Fecha de actualización**: Abril 2026
- **Versión**: 1.0
- **Licencia**: Uso privado

---

**¡Gracias por usar la Plataforma de Pruebas de Seguridad!** 🚀
