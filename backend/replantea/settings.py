import os
import sys
import urllib.parse
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("SECRET_KEY", "django-insecure-dev-only-change-before-deploy")
DEBUG = os.environ.get("DEBUG", "1") == "1"

# --- Multiempresa por hostname completo ---
# El middleware EmpresaMiddleware busca la Empresa por dominio exacto (ej. portal.vyp.co).
# En desarrollo, establece EMPRESA_POR_DEFECTO con el hostname que uses localmente
# (ej. portal.vyp.co si editas /etc/hosts, o vyp.localhost si el navegador lo resuelve).
EMPRESA_POR_DEFECTO = os.environ.get("EMPRESA_POR_DEFECTO", "")
# IP pública del servidor — se muestra en el admin como instrucción DNS al cliente.
SERVIDOR_IP = os.environ.get("SERVIDOR_IP", "2.31.84.237")

ALLOWED_HOSTS = os.environ.get("ALLOWED_HOSTS", "*").split(",")
CSRF_TRUSTED_ORIGINS = [
    o for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o
]

# Llave Fernet para cifrar los tokens IMX en BD (base64 de 32 bytes aleatorios).
# Generar con: python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"
CLAVE_CIFRADO = os.environ.get("CLAVE_CIFRADO", "")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "ninja",
    # Replantea
    "usuarios",
    "proyectos",
    "solicitudes",
    "recaudos",
    # Portal de clientes
    "empresas",
    "ingemax",
    "cuentas",
    "portal",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "empresas.middleware.EmpresaMiddleware",
]

ROOT_URLCONF = "replantea.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "empresas.context_processors.empresa",
            ],
        },
    },
]

ASGI_APPLICATION = "replantea.asgi.application"

# --- Base de datos ---
_db_url = os.environ.get("DATABASE_URL", "sqlite:///db.sqlite3")
if _db_url.startswith("postgresql"):
    _u = urllib.parse.urlparse(_db_url)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": _u.path.lstrip("/"),
            "USER": _u.username,
            "PASSWORD": _u.password,
            "HOST": _u.hostname,
            "PORT": _u.port or 5432,
            # Conexiones persistentes: cada hilo reutiliza la suya (antes, una nueva por petición
            # agotaba las 100 conexiones de PostgreSQL con carga alta)
            "CONN_MAX_AGE": int(os.environ.get("DB_CONN_MAX_AGE", "60")),
            "CONN_HEALTH_CHECKS": True,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

# --- Caché en BD (para IngeMAX y rate-limit de OTP) ---
# Con REDIS_URL (servidor) la caché va en Redis, compartida por todos los procesos;
# sin ella (desarrollo y pruebas), en la base de datos.
if os.environ.get("REDIS_URL"):
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": os.environ["REDIS_URL"],
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.db.DatabaseCache",
            "LOCATION": "cache_portal",
        }
    }
# Minutos que se guardan en caché las respuestas de IngeMAX por cliente
IMX_CACHE_MINUTOS = int(os.environ.get("IMX_CACHE_MINUTOS", "5"))
# Consultas simultáneas a IngeMAX por proceso, y cuánto espera turno una consulta (s)
IMX_MAX_SIMULTANEAS = int(os.environ.get("IMX_MAX_SIMULTANEAS", "2"))
IMX_ESPERA_CUPO = float(os.environ.get("IMX_ESPERA_CUPO", "25"))
# Correos del portal en segundo plano (en las pruebas automáticas, en línea)
CORREO_ASINCRONO = os.environ.get("CORREO_ASINCRONO", "1") == "1" and "test" not in sys.argv
# Recaudos: al abrir la pantalla se arma en segundo plano el índice de encargos
# de IngeMAX (unos 15-30 s), para que subir el archivo no tenga que esperarlo.
RECAUDOS_PRECALENTAR = os.environ.get("RECAUDOS_PRECALENTAR", "1") == "1" and "test" not in sys.argv

AUTH_USER_MODEL = "usuarios.Usuario"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-co"
TIME_ZONE = "America/Bogota"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
_PROTO = Path("/app/prototipo")
STATICFILES_DIRS = [_PROTO] if _PROTO.exists() else []
STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Sesiones ---
# 30 días (el portal de clientes requiere sesiones largas).
SESSION_COOKIE_AGE = 60 * 60 * 24 * 30
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
# Caddy termina HTTPS y reenvía por HTTP interno
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# --- Código de acceso del portal (OTP) ---
CODIGO_MINUTOS_VIGENCIA = int(os.environ.get("CODIGO_MINUTOS_VIGENCIA", "10"))
CODIGO_MAX_INTENTOS = int(os.environ.get("CODIGO_MAX_INTENTOS", "5"))
CODIGO_MAX_ENVIOS_HORA = int(os.environ.get("CODIGO_MAX_ENVIOS_HORA", "5"))

# En desarrollo OTP_MOSTRAR=1 incluye el código en un mensaje flash para pruebas.
# En producción debe ser 0 y el correo SMTP debe estar configurado.
OTP_MOSTRAR = os.environ.get("OTP_MOSTRAR", "0") == "1"

# --- Correo ---
# Con BREVO_API_KEY activo se usa el backend de Brevo; sin él, cae al backend
# configurado por EMAIL_BACKEND (consola en desarrollo, SMTP si se prefiere).
BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "")
EMAIL_FROM = os.environ.get("EMAIL_FROM", "no-responder@portal.local")
EMAIL_FROM_NAME = os.environ.get("EMAIL_FROM_NAME", "Portal de Clientes")
DEFAULT_FROM_EMAIL = f"{EMAIL_FROM_NAME} <{EMAIL_FROM}>"

if BREVO_API_KEY:
    EMAIL_BACKEND = "correo.backend.BrevoEmailBackend"
else:
    EMAIL_BACKEND = os.environ.get(
        "EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend"
    )
    EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "1") == "1"
    # Sin límite, un SMTP que no responde dejaría colgado el envío del código
    # de firma (que va en línea con la petición).
    EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "15"))

LOGGING = {
    "version": 1,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"portal": {"handlers": ["console"], "level": "INFO"}},
}
