from pathlib import Path
import os

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


# --------------------------------------------------------------------------- #
#  Sécurité                                                                   #
# --------------------------------------------------------------------------- #
# ⚠️ En production : charger depuis une variable d'environnement
SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "django-insecure-9s111xig#(#0xhevktwjypv-y2w!%urrdni1(g0df3qysj)hz8",
)

# ⚠️ En production : DEBUG = False
DEBUG = os.environ.get("DJANGO_DEBUG", "True").lower() == "true"

# ---------------------------------------------------------------------------
# Multi-tenancy
# ---------------------------------------------------------------------------
TENANT_BASE_DOMAIN = os.environ.get("TENANT_BASE_DOMAIN", "patisserieos.tn")
TENANT_HEADER_NAME = os.environ.get("TENANT_HEADER_NAME", "X-Tenant-Slug")
TENANT_URL_EXEMPT_PREFIXES = [
    "/admin/",
    "/api/auth/",
    "/api/platform/",
    "/health/",
    "/ready/",
    "/static/",
    "/media/",
    "/favicon.ico",
    "/robots.txt",
]
TENANT_REQUIRE_TENANT = (
    os.environ.get("TENANT_REQUIRE_TENANT", "False").lower() == "true"
)
TENANT_CACHE_TTL = int(os.environ.get("TENANT_CACHE_TTL", "300"))

# ---------------------------------------------------------------------------
# ALLOWED_HOSTS — APRÈS TENANT_BASE_DOMAIN
# ---------------------------------------------------------------------------
ALLOWED_HOSTS = [
    "localhost",
    "127.0.0.1",
    "[::1]",
    f".{TENANT_BASE_DOMAIN}",
    ".lvh.me",
]


# --------------------------------------------------------------------------- #
#  Applications                                                               #
# --------------------------------------------------------------------------- #
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

# Applications tierces (Third-party)
THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt",
    "django_filters",
]

# Toutes vos apps métier. L'ordre est important pour les dépendances de FK :
# - core et tenants d'abord (modèles de base)
# - puis les apps qui en dépendent
LOCAL_APPS = [
    # Socle
    "apps.core",
    "apps.tenants",
    "apps.accounts",
    "apps.permissions",

    # Organisation
    "apps.branches",
    "apps.stores",
    "apps.employees",

    # Catalogue
    "apps.categories",
    "apps.products",
    "apps.product_variants",
    "apps.ingredients",
    "apps.customizations",

    # Ventes
    "apps.customers",
    "apps.carts",
    "apps.orders",
    "apps.order_items",
    "apps.pos",
    "apps.payments",
    "apps.refunds",
    "apps.invoices",
    "apps.coupons",
    "apps.promotions",
    "apps.loyalty",
    "apps.deliveries",

    # Stock & Production
    "apps.inventory",
    "apps.production",
    "apps.suppliers",
    "apps.purchases",

    # Caisse
    "apps.cash_register",

    # SaaS & Support
    "apps.subscriptions",
    "apps.support",
    "apps.notifications",
    "apps.reviews",
    "apps.qr_codes",

    # Analytics & Audit
    "apps.analytics",
    "apps.reports",
    "apps.audit_logs",

    # API
    "apps.api",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS


# --------------------------------------------------------------------------- #
#  Middleware                                                                 #
# --------------------------------------------------------------------------- #
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.core.middleware.TenantMiddleware",       
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # ⚠️ Ajoutez ici votre middleware tenant (ex. apps.core.middleware.TenantMiddleware)
    # une fois que vous l'aurez créé.
]


# --------------------------------------------------------------------------- #
#  URLs / Templates / WSGI                                                    #
# --------------------------------------------------------------------------- #
ROOT_URLCONF = "config.urls"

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
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"


# --------------------------------------------------------------------------- #
#  Base de données (MySQL / XAMPP via pymysql)                                #
# --------------------------------------------------------------------------- #
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': 'patisserie_db',
        'USER': 'postgres',
        'PASSWORD': '1132',  # Ton vrai mot de passe PostgreSQL
        'HOST': '127.0.0.1',
        'PORT': '5432',
    }
}


# --------------------------------------------------------------------------- #
#  Authentification                                                           #
# --------------------------------------------------------------------------- #
AUTH_USER_MODEL = "accounts.User"  # ⚠️ adaptez au nom réel de votre modèle User

# Backends d'authentification
AUTHENTICATION_BACKENDS = [
    "apps.accounts.backends.EmailBackend",
    "django.contrib.auth.backends.ModelBackend",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# --------------------------------------------------------------------------- #
#  Internationalisation (marché tunisien)                                     #
# --------------------------------------------------------------------------- #
LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Africa/Tunis"
USE_I18N = True
USE_L10N = True
USE_TZ = True


# --------------------------------------------------------------------------- #
#  Fichiers statiques & médias                                                #
# --------------------------------------------------------------------------- #
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"] if (BASE_DIR / "static").exists() else []

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"


# --------------------------------------------------------------------------- #
#  Divers                                                                     #
# --------------------------------------------------------------------------- #
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Sessions
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_AGE = 60 * 60 * 8  # 8h (adapté à une journée de travail)

# CSRF / Sécurité (à durcir en prod)
CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"

# Logging minimal (à étendre en prod)
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {"class": "logging.StreamHandler"},
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
}

import datetime

# ---------------------------------------------------------------------------
# REST Framework
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.api.pagination.StandardPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "EXCEPTION_HANDLER": "apps.api.exceptions.api_exception_handler",
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "DEFAULT_THROTTLE_CLASSES": [],
    "DEFAULT_THROTTLE_RATES": {
        "auth": "10/min",
        "user": "1000/hour",
    },
    "DATETIME_FORMAT": "%Y-%m-%dT%H:%M:%S%z",
}

# ---------------------------------------------------------------------------
# JWT
# ---------------------------------------------------------------------------
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": datetime.timedelta(hours=1),
    "REFRESH_TOKEN_LIFETIME": datetime.timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": False,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}

