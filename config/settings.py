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
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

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
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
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
# Local: SQLite. Producción: define DB_NAME, DB_USER, DB_PASSWORD, DB_HOST y se usa PostgreSQL.
if os.environ.get("DB_NAME"):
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

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Versión vigente del texto de autorización de datos. Si la cambias,
# todos los acudientes tendrán que aceptarla de nuevo en su próximo ingreso.
VERSION_AUTORIZACION = "2026-1"

# Subida de documentos del colegio (hasta 15 MB).
DATA_UPLOAD_MAX_MEMORY_SIZE = 16 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 16 * 1024 * 1024

# --- Correo ----------------------------------------------------------------
# Local: los correos (p. ej. recuperar contraseña) se imprimen en la consola.
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "no-responder@colegio.local")

# --- Idioma y zona horaria -------------------------------------------------
LANGUAGE_CODE = "es-co"
TIME_ZONE = "America/Bogota"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Sesiones --------------------------------------------------------------
SESSION_COOKIE_AGE = 60 * 60 * 24 * 7  # una semana; luego hay que volver a ingresar
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"

# Freno a la adivinación de contraseñas (ver cuentas/proteccion.py)
INGRESO_MAX_INTENTOS_USUARIO = 5
INGRESO_MAX_INTENTOS_IP = 30
INGRESO_BLOQUEO_MINUTOS = 15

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
