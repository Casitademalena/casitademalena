import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# --- Seguridad -------------------------------------------------------------
# En producción: define DJANGO_SECRET_KEY y DJANGO_ALLOWED_HOSTS (y NO definas DJANGO_DEBUG).
CLAVE_LOCAL = "solo-para-pruebas-locales-cambiar-en-produccion"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", CLAVE_LOCAL)
# El modo depuración muestra detalles internos si algo falla: solo se enciende solo con «runserver»
# (pruebas en el computador) o si se pide de forma explícita con DJANGO_DEBUG=1. En el servidor queda apagado.
_ORDEN = sys.argv[1] if len(sys.argv) > 1 and sys.argv[0].endswith("manage.py") else ""
DEBUG = os.environ.get("DJANGO_DEBUG", "1" if _ORDEN == "runserver" else "0") == "1"
# Pon DETRAS_DE_PROXY=1 si el servidor está detrás de Nginx/Cloudflare/etc. (para saber la IP real de cada visita).
DETRAS_DE_PROXY = os.environ.get("DETRAS_DE_PROXY", "0") == "1"
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
# Orígenes https desde los que se aceptan formularios (p. ej. https://portal.colegio.edu.co). Separados por comas.
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]
# Railway publica la dirección del servicio en RAILWAY_PUBLIC_DOMAIN: se acepta sola, sin configurarla a mano.
if os.environ.get("RAILWAY_PUBLIC_DOMAIN"):
    _dominio_railway = os.environ["RAILWAY_PUBLIC_DOMAIN"]
    if _dominio_railway not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_dominio_railway)
    if f"https://{_dominio_railway}" not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(f"https://{_dominio_railway}")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "cuentas",
    "academico",
    "mensajes",
    "documentos",
    "pagos",
    "certificados",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Sirve los archivos estáticos (CSS) en el servidor de producción, sin Nginx.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "cuentas.middleware.InactividadMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "cuentas.middleware.CabecerasSeguridadMiddleware",
    "cuentas.middleware.ConsentimientoMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "config.contexto.colegio",
            ],
        },
    },
]

# --- Base de datos ---------------------------------------------------------
# Local: SQLite. Producción: PostgreSQL con DATABASE_URL (la da Railway) o con DB_NAME, DB_USER, DB_PASSWORD, DB_HOST.
if os.environ.get("DATABASE_URL"):
    import dj_database_url

    DATABASES = {
        "default": dj_database_url.parse(
            os.environ["DATABASE_URL"], conn_max_age=60, conn_health_checks=True
        )
    }
elif os.environ.get("DB_NAME"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["DB_NAME"],
            "USER": os.environ.get("DB_USER", ""),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "HOST": os.environ.get("DB_HOST", "localhost"),
            "PORT": os.environ.get("DB_PORT", "5432"),
            "CONN_MAX_AGE": 60,
            "CONN_HEALTH_CHECKS": True,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            # DB_SQLITE permite usar otra base, p. ej. una solo para la demo: DB_SQLITE=demo.sqlite3
            "NAME": os.environ.get("DB_SQLITE") or BASE_DIR / "db.sqlite3",
            "OPTIONS": {
                # Varias personas guardando a la vez: espera su turno en vez de fallar con «database is locked».
                "timeout": 30,
                "transaction_mode": "IMMEDIATE",
                "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
            },
        }
    }

# --- Usuarios y contraseñas -------------------------------------------------
AUTH_USER_MODEL = "cuentas.Usuario"
# Se ingresa con el número de cédula; el nombre de usuario sirve de respaldo (p. ej. personal sin cédula registrada).
AUTHENTICATION_BACKENDS = ["cuentas.backends.CedulaOUsuarioBackend"]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "inicio"
LOGOUT_REDIRECT_URL = "login"

# Pedido por el colegio: mínimo 6 caracteres y se permite que la contraseña sea el número de cédula (solo números).
# Se siguen rechazando las muy comunes («123456») y las parecidas al nombre o apellido.
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
     "OPTIONS": {"user_attributes": ("first_name", "last_name")}},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 6}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

# Versión vigente del texto de autorización de datos. Si la cambias,
# todos los acudientes tendrán que aceptarla de nuevo en su próximo ingreso.
VERSION_AUTORIZACION = "2026-1"

# Subida de documentos del colegio (hasta 15 MB).
DATA_UPLOAD_MAX_MEMORY_SIZE = 16 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 16 * 1024 * 1024

# --- Correo ----------------------------------------------------------------
# Local: los correos (p. ej. recuperar contraseña) se imprimen en la consola.
# Producción en Railway: Railway bloquea el correo SMTP en los planes Trial y Hobby, así que se envía por la
# API de Resend (HTTPS). Basta con definir RESEND_API_KEY y DEFAULT_FROM_EMAIL (una dirección del dominio verificado).
# Otro servidor con SMTP: EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend y EMAIL_HOST, EMAIL_PORT, etc.
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "no-responder@colegio.local")
if os.environ.get("RESEND_API_KEY") and _ORDEN != "test":
    INSTALLED_APPS.append("anymail")
    EMAIL_BACKEND = "anymail.backends.resend.EmailBackend"
    ANYMAIL = {"RESEND_API_KEY": os.environ["RESEND_API_KEY"]}
else:
    EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "1") == "1"
EMAIL_TIMEOUT = 20

# --- Idioma y zona horaria -------------------------------------------------
LANGUAGE_CODE = "es-co"
TIME_ZONE = "America/Bogota"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # En el servidor: archivos comprimidos y con nombre único (el navegador los guarda sin riesgo de ver uno viejo).
    # En local, en las pruebas o si aún no se corrió collectstatic: los normales.
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        if not DEBUG and (_ORDEN == "collectstatic" or (_ORDEN != "test" and (STATIC_ROOT / "staticfiles.json").exists()))
        else "django.contrib.staticfiles.storage.StaticFilesStorage"
    },
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Sesiones --------------------------------------------------------------
# Sin usar el portal durante este tiempo, la sesión se cierra sola (ver cuentas/middleware.py).
# Cada clic reinicia el conteo, así que a quien está trabajando no se le cierra.
SESION_INACTIVIDAD_MINUTOS = float(os.environ.get("SESION_INACTIVIDAD_MINUTOS", "15"))
SESSION_COOKIE_AGE = 60 * 60 * 12  # tope absoluto de respaldo: 12 horas, aunque se use sin parar
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"

# Freno a la adivinación de contraseñas (ver cuentas/proteccion.py)
INGRESO_MAX_INTENTOS_USUARIO = 5
INGRESO_MAX_INTENTOS_IP = 30
INGRESO_BLOQUEO_MINUTOS = 15

# --- Registro de errores -----------------------------------------------------
# Los errores del servidor salen en los registros (logs) de Railway para poder revisarlos.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"consola": {"class": "logging.StreamHandler"}},
    "loggers": {"django": {"handlers": ["consola"], "level": os.environ.get("DJANGO_LOG_LEVEL", "WARNING")}},
}

# --- Endurecimiento en producción ------------------------------------------
if not DEBUG and _ORDEN != "test":
    # DJANGO_HTTPS=0 solo para probar el servidor de producción en un computador sin certificado.
    if os.environ.get("DJANGO_HTTPS", "1") == "1":
        SESSION_COOKIE_SECURE = True
        CSRF_COOKIE_SECURE = True
        SECURE_SSL_REDIRECT = True
        SECURE_HSTS_SECONDS = 31536000
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_HSTS_PRELOAD = False
    SECURE_REFERRER_POLICY = "same-origin"
