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
    "drf_spectacular",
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
    # Per user, for the chatbot only: every question spends LLM quota. Counters live in the
    # default cache, which is per process until a shared CACHES backend is configured.
    "DEFAULT_THROTTLE_RATES": {"chat": env("CHAT_THROTTLE_RATE", "10/min")},
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "School AI Assistant API",
    "DESCRIPTION": "Course catalog, FAQ, timetable, and chatbot endpoints.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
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


# Embeddings for the catalog rows (work item 006)
# Every Course/FAQ/Class_Timetable row stores its vector in an `embedding` VECTOR(384)
# column; the write path lives in catalog/services/embeddings.py and the reasoning in
# docs/adr/003-embeddings-per-catalog-row.md. Read per call by
# catalog.embeddings.get_provider(), so tests can override with ``override_settings``.
EMBEDDINGS = {
    # local: sentence-transformers MiniLM (offline, default). fake: deterministic
    # vectors, for tests only.
    "PROVIDER": env("EMBEDDING_PROVIDER", "local"),
    # A sentence-transformers model name; must emit 384-float vectors, the column size.
    "MODEL": env("EMBEDDING_MODEL", "all-MiniLM-L6-v2"),
}


# OpenRouter / LLM for the chatbot (work items 008-009)
# Read per client construction, so tests can override with ``override_settings``. The key is
# optional at import time: the rest of the API and the test suite do not need it. A missing key
# becomes a clear OpenRouterError only when a chat call is actually attempted.
LLM = {
    "API_KEY": env("OPENROUTER_API_KEY", ""),
    # A current OpenRouter free model that advertises tool calling. Override per environment.
    "MODEL": env("OPENROUTER_MODEL", "z-ai/glm-5.3:free"),
    "BASE_URL": env("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
    "TIMEOUT": int(env("OPENROUTER_TIMEOUT", "60")),
    # Optional OpenRouter attribution headers.
    "SITE_URL": env("OPENROUTER_SITE_URL", ""),
    "APP_NAME": env("OPENROUTER_APP_NAME", "School AI Assistant"),
    # A model that keeps requesting tools stops here instead of looping forever.
    "MAX_ITERATIONS": int(env("AGENT_MAX_ITERATIONS", "6")),
    # How many rows each search tool returns to the model per call.
    "TOOL_RESULT_LIMIT": int(env("AGENT_TOOL_RESULT_LIMIT", "5")),
}
