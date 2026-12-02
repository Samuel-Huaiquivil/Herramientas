import os
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_bool(nombre, defecto=False):
    return os.getenv(nombre, str(defecto)).strip().lower() in ("1", "true", "yes", "on")


def env_lista(nombre, defecto=""):
    return [x.strip() for x in os.getenv(nombre, defecto).split(",") if x.strip()]


DEBUG = env_bool("DJANGO_DEBUG", False)
HTTPS = env_bool("DJANGO_HTTPS", False)

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "inseguro-solo-para-desarrollo-local"
    else:
        raise ImproperlyConfigured("Define DJANGO_SECRET_KEY en el entorno o en .env")

ALLOWED_HOSTS = env_lista("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_lista("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "inventario",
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
]

ROOT_URLCONF = "config.urls"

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
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# --- Base de datos (Actividad 5) ---
# Cifrado EN TRÁNSITO: sslmode controla si la conexión a PostgreSQL va cifrada.
#   prefer      : usa TLS si el servidor lo ofrece, pero acepta texto plano (default local)
#   require     : exige TLS, pero NO valida el certificado -> vulnerable a man-in-the-middle
#   verify-full : exige TLS, valida el certificado contra la CA y que el nombre
#                 del host coincida. Es el valor correcto contra RDS.
# verify-full necesita el bundle de CAs de RDS en DB_SSLROOTCERT.
# El cifrado EN REPOSO es otra cosa: se activa al crear la instancia RDS y no
# se configura desde aquí.
DB_OPCIONES = {"sslmode": os.getenv("DB_SSLMODE", "prefer")}
_ca = os.getenv("DB_SSLROOTCERT", "").strip()
if _ca:
    DB_OPCIONES["sslrootcert"] = _ca

# Credenciales: si DB_SECRET_ARN está definido, se leen de AWS Secrets Manager
# (sin claves de acceso: boto3 usa el perfil de instancia de la EC2). Si no,
# salen del .env, que es lo que ocurre en desarrollo local.
DB_USUARIO = os.getenv("DB_USER", "postgres")
DB_CLAVE = os.getenv("DB_PASSWORD", "")
DB_SECRET_ARN = os.getenv("DB_SECRET_ARN", "").strip()
DB_CREDENCIALES_DESDE = ".env"

if DB_SECRET_ARN:
    from .secretos import ErrorSecreto, leer_secreto

    try:
        _secreto = leer_secreto(DB_SECRET_ARN)
        DB_USUARIO = _secreto.get("username") or DB_USUARIO
        DB_CLAVE = _secreto.get("password") or DB_CLAVE
        DB_CREDENCIALES_DESDE = f"AWS Secrets Manager ({DB_SECRET_ARN})"
    except ErrorSecreto as e:
        # Si hay respaldo en el .env seguimos; si no, es mejor fallar ahora y
        # fuerte que arrancar y morir en la primera consulta.
        if DB_CLAVE:
            DB_CREDENCIALES_DESDE = f".env (falló el secreto: {e})"
        else:
            raise ImproperlyConfigured(
                f"No se pudo leer DB_SECRET_ARN y no hay DB_PASSWORD de respaldo. {e}"
            )

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("DB_NAME", "herramientas"),
        "USER": DB_USUARIO,
        "PASSWORD": DB_CLAVE,
        "HOST": os.getenv("DB_HOST", "localhost"),
        "PORT": os.getenv("DB_PORT", "5432"),
        "OPTIONS": DB_OPCIONES,
        "CONN_MAX_AGE": int(os.getenv("DB_CONN_MAX_AGE", "60")),
    }
}

# --- Actividad 3: hashing de contraseñas ---
# El orden importa: Django usa el PRIMERO para guardar contraseñas nuevas y
# reconoce los demás para verificar las antiguas. Al iniciar sesión, una clave
# guardada con PBKDF2 se re-escribe automáticamente con Argon2 (migración
# transparente). Nunca se almacena la contraseña, solo el hash con su salt.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",       # ganador del Password Hashing Competition
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",       # default de Django
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-cl"
TIME_ZONE = "America/Santiago"
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Archivos estáticos: los sirve WhiteNoise desde gunicorn (sin configurar nginx para eso)
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
if not DEBUG:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
    }

# --- Autenticación y sesiones ---
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"
SESSION_COOKIE_AGE = 60 * 60 * 8  # 8 horas
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True

if HTTPS:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # nginx lo envía
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False

# --- API ---
REST_FRAMEWORK = {
    # JWT primero: si llega el header Authorization: Bearer <token> se usa ese.
    # SessionAuthentication se mantiene para el navegador y la API navegable.
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "EXCEPTION_HANDLER": "inventario.api_errores.manejador",
    "DEFAULT_PERMISSION_CLASSES": ["inventario.permisos.PermisosDeModelo"],
    "DEFAULT_RENDERER_CLASSES": (
        ["rest_framework.renderers.JSONRenderer", "rest_framework.renderers.BrowsableAPIRenderer"]
        if DEBUG
        else ["rest_framework.renderers.JSONRenderer"]
    ),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
}

# --- JWT (Actividad 1) ---
# Vida corta del access token para limitar el daño si se filtra; el refresh se
# rota en cada uso y el anterior queda en la lista negra (revocable).
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
}
