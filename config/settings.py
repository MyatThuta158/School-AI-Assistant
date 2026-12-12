"""
Django settings for School AI Assistance project.

Every environment-specific value comes from the process environment, falling back
to `.env` at the repository root. `.env.example` documents each key. Values are
read once at import, and a missing required value stops startup immediately.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Real environment variables win over `.env`, so a deployment never has to edit the file.
load_dotenv(BASE_DIR / ".env")


def env(name: str, default: str | None = None) -> str:
    """Read a setting from the environment, failing fast when it has no value."""
    value = os.environ.get(name, default)
    if value is None or (value == "" and default is None):
        raise ImproperlyConfigured(f"{name} is not set. Add it to .env (see .env.example).")
    return value


def env_bool(name: str, default: bool = False) -> bool:
    """Read a boolean setting, accepting true/false, yes/no and 1/0."""
    return env(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


SECRET_KEY = env("SECRET_KEY")
DEBUG = env_bool("DEBUG")
ALLOWED_HOSTS = [host.strip() for host in env("ALLOWED_HOSTS", "").split(",") if host.strip()]


# Application definition

INSTALLED_APPS = [
    "accounts",
    "catalog",
    "rest_framework",
    "corsheaders",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

AUTH_USER_MODEL = "accounts.User"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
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
        "DIRS": [],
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


# Database
# SQL Server via mssql-django. https://github.com/microsoft/mssql-django

DATABASES = {
    "default": {
        # Project subclass of mssql-django: native `uniqueidentifier` for UUIDField.
        "ENGINE": "config.db_backend",
        "NAME": env("DB_NAME"),
        "HOST": env("DB_HOST"),
        "PORT": env("DB_PORT", ""),
        "USER": env("DB_USER", ""),
        "PASSWORD": env("DB_PASSWORD", ""),
        "OPTIONS": {
            "driver": env("DB_DRIVER", "ODBC Driver 18 for SQL Server"),
            "Trusted_Connection": env("DB_TRUSTED_CONNECTION", "yes"),
            "extra_params": (
                "Encrypt=yes;"
                f"TrustServerCertificate={'yes' if env_bool('DB_TRUST_SERVER_CERTIFICATE') else 'no'}"
            ),
        },
    }
}


# Password validation
# https://docs.djangoproject.com/en/6.1/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


# Internationalization
# https://docs.djangoproject.com/en/6.1/topics/i18n/

LANGUAGE_CODE = "en-us"

TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.1/howto/static-files/

STATIC_URL = "static/"


# Django REST framework
# https://www.django-rest-framework.org/api-guide/settings/

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    # Reads are public; writes need a staff account (see catalog/permissions.py).
    "DEFAULT_PERMISSION_CLASSES": [
        "catalog.permissions.IsStaffOrReadOnly",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_FILTER_BACKENDS": [
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
}

# Browser clients on other origins. Empty means same-origin only (the safe default).
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in env("CORS_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]


# Email
# https://docs.djangoproject.com/en/6.1/topics/email/#topic-email-configuration

MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.console.EmailBackend",
    },
}


# Embeddings for semantic search (work item 005)
# The provider implementations live in catalog/embeddings/; the reasoning in
# docs/adr/002-vector-storage.md. Read per call by catalog.embeddings.get_provider(),
# so tests can override with ``override_settings``.
EMBEDDINGS = {
    # local: sentence-transformers MiniLM (offline, default). http: OpenAI-compatible
    # API. fake: deterministic vectors, for tests only.
    "PROVIDER": env("EMBEDDING_PROVIDER", "local"),
    # local: a sentence-transformers model name. http: the API's model id (must emit
    # 384-float vectors -- the Embedding table stores VECTOR(384)).
    "MODEL": env("EMBEDDING_MODEL", "all-MiniLM-L6-v2"),
    # http only: e.g. https://api.openai.com/v1 -- {API_BASE}/embeddings is called.
    "API_BASE": env("EMBEDDING_API_BASE", ""),
    "API_KEY": env("EMBEDDING_API_KEY", ""),
}
