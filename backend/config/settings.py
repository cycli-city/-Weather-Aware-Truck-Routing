"""Django settings for the Weather-Aware Truck Routing service.

Configuration is environment-driven (12-factor) so one image runs locally, in CI
and in production. Defaults are production-safe (``DEBUG`` off, secret key
required); ``DJANGO_DEBUG=1`` relaxes them for local development. Every variable
is documented in ``.env.example`` at the repository root.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from config.env import env_bool, env_float, env_int, env_list, env_optional_str, env_str

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BASE_DIR.parent

# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
DEBUG = env_bool("DJANGO_DEBUG", default=False)
SECRET_KEY = env_str(
    "DJANGO_SECRET_KEY",
    "django-insecure-local-development-only" if DEBUG else None,
)

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", ["localhost", "127.0.0.1", "[::1]"])
if render_hostname := env_optional_str("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(render_hostname)
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", [])

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "drf_spectacular",
    "planner",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "config.middleware.SecurityHeadersMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "planner.api.middleware.RequestIdMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    }
]

# The service is stateless: no models, sessions or users, hence no database.
DATABASES: dict[str, Any] = {}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

# ---------------------------------------------------------------------------
# Static files and the compiled single-page frontend
# ---------------------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

# The Vite build output is served from the site root (index.html at "/").
FRONTEND_DIST_DIR = Path(env_str("FRONTEND_DIST_DIR", str(REPO_ROOT / "frontend" / "dist")))
if FRONTEND_DIST_DIR.is_dir():
    WHITENOISE_ROOT = FRONTEND_DIST_DIR
WHITENOISE_INDEX_FILE = True
# Vite fingerprints assets ("index-B1a2c3d4.js"): cache them forever.
WHITENOISE_IMMUTABLE_FILE_TEST = r"^/assets/.+-[A-Za-z0-9_-]{8,}\.[A-Za-z0-9]+$"

# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------
CORS_ALLOWED_ORIGINS = env_list(
    "CORS_ALLOWED_ORIGINS",
    ["http://localhost:5173", "http://127.0.0.1:5173"] if DEBUG else [],
)
CORS_URLS_REGEX = r"^/api/.*$"

if env_bool("DJANGO_TRUST_X_FORWARDED_PROTO", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", default=False)
SECURE_REDIRECT_EXEMPT = [r"^api/v1/health$"]
SECURE_HSTS_SECONDS = env_int("DJANGO_HSTS_SECONDS", 0, minimum=0)
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
# The single-page app loads code, styles and fonts only from this origin, and
# basemap tiles, glyphs and sprites from the basemap host (see basemap.ts).
BASEMAP_ORIGIN = env_str("BASEMAP_ORIGIN", "https://tiles.openfreemap.org")
CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",  # MapLibre positions map controls with inline styles
        f"img-src 'self' data: blob: {BASEMAP_ORIGIN}",
        "font-src 'self'",
        f"connect-src 'self' {BASEMAP_ORIGIN}",
        "worker-src 'self' blob:",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)
CONTENT_SECURITY_POLICY_EXEMPT_PREFIXES = ["/api/docs/"]
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
DATA_UPLOAD_MAX_MEMORY_SIZE = 512 * 1024  # largest legitimate body is ~60 kB

# ---------------------------------------------------------------------------
# Cache (upstream responses: routes, forecasts, geocoding; also rate limiting)
# ---------------------------------------------------------------------------
CACHE_BACKEND = env_str("CACHE_BACKEND", "locmem")
CACHES: dict[str, dict[str, Any]]
if CACHE_BACKEND == "redis":
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": env_str("REDIS_URL"),
        }
    }
elif CACHE_BACKEND == "file":
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
            "LOCATION": env_str("CACHE_DIR", str(Path(tempfile.gettempdir()) / "wxroute-cache")),
            "OPTIONS": {"MAX_ENTRIES": 20_000, "CULL_FREQUENCY": 4},
        }
    }
elif CACHE_BACKEND == "locmem":
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "OPTIONS": {"MAX_ENTRIES": 5_000},
        }
    }
else:
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("CACHE_BACKEND must be one of: locmem, file, redis.")

# ---------------------------------------------------------------------------
# REST API
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "planner.api.errors.api_exception_handler",
    "DEFAULT_THROTTLE_RATES": {
        "plan": env_str("THROTTLE_PLAN_RATE", "60/hour"),
        "corridor": env_str("THROTTLE_CORRIDOR_RATE", "60/hour"),
        "geocode": env_str("THROTTLE_GEOCODE_RATE", "900/hour"),
    },
    "NUM_PROXIES": env_int("NUM_PROXIES", 0, minimum=0) or None,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Weather-Aware Truck Routing API",
    "DESCRIPTION": (
        "Plans three truck route options, samples the forecast at each checkpoint for the "
        "truck's estimated arrival time, classifies weather risk with load-aware rules and "
        "recommends the safest route."
    ),
    "VERSION": "1.0.0",
    "OAS_VERSION": "3.1.0",  # JSON-Schema compatible: responses are validated against it in tests
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {
        "RiskLevelEnum": "planner.api.serializers.RISK_LEVEL_CHOICES",
        "HazardEnum": "planner.api.serializers.HAZARD_CHOICES",
        "StopKindEnum": "planner.api.serializers.STOP_KIND_CHOICES",
        "CriterionEnum": "planner.api.serializers.CRITERION_CHOICES",
        "NoticeSeverityEnum": "planner.api.serializers.NOTICE_SEVERITY_CHOICES",
        "NoticeCodeEnum": "planner.api.serializers.NOTICE_CODE_CHOICES",
        "RoutingEngineEnum": "planner.api.serializers.ENGINE_CHOICES",
        "VehicleProfileEnum": "planner.api.serializers.VEHICLE_PROFILE_CHOICES",
    },
}

# ---------------------------------------------------------------------------
# Logging (request id is attached to every record by RequestIdLogFilter)
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"request_id": {"()": "planner.api.middleware.RequestIdLogFilter"}},
    "formatters": {
        "console": {
            "format": "%(asctime)s %(levelname)s [%(name)s] [req:%(request_id)s] %(message)s",
        }
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "console",
            "filters": ["request_id"],
        }
    },
    "root": {"handlers": ["console"], "level": env_str("LOG_LEVEL", "INFO")},
    "loggers": {
        "httpx": {"level": "WARNING"},
        "httpcore": {"level": "WARNING"},
    },
}

# ---------------------------------------------------------------------------
# Planner (read through planner.conf.get_planner_settings for typed access)
# ---------------------------------------------------------------------------
PLANNER = {
    "HTTP_USER_AGENT": env_str("HTTP_USER_AGENT", "weather-aware-truck-routing/1.0"),
    "HTTP_TIMEOUT_S": env_float("HTTP_TIMEOUT_S", 20.0, minimum=1.0),
    "VALHALLA_URL": env_str("VALHALLA_URL", "https://valhalla1.openstreetmap.de"),
    "VALHALLA_MAX_DISTANCE_KM": env_float("VALHALLA_MAX_DISTANCE_KM", 1490.0, minimum=10.0),
    "OSRM_URL": env_str("OSRM_URL", "https://router.project-osrm.org"),
    # Commercial keys are only accepted by the customer endpoint.
    "OPEN_METEO_FORECAST_URL": env_str(
        "OPEN_METEO_FORECAST_URL",
        "https://customer-api.open-meteo.com/v1/forecast"
        if env_optional_str("OPEN_METEO_API_KEY")
        else "https://api.open-meteo.com/v1/forecast",
    ),
    "OPEN_METEO_GEOCODING_URL": env_str(
        "OPEN_METEO_GEOCODING_URL", "https://geocoding-api.open-meteo.com/v1/search"
    ),
    "OPEN_METEO_API_KEY": env_optional_str("OPEN_METEO_API_KEY"),
    "GEOCODING_COUNTRY_CODES": env_list("GEOCODING_COUNTRY_CODES", ["US", "CA", "MX"]),
    "CHECKPOINT_WEATHER_LOCATION_BUDGET": env_int(
        "CHECKPOINT_WEATHER_LOCATION_BUDGET", 250, minimum=10
    ),
    "HEATMAP_CELL_BUDGET": env_int("HEATMAP_CELL_BUDGET", 250, minimum=20),
    "CORRIDOR_RADIUS_MI": env_float("CORRIDOR_RADIUS_MI", 30.0, minimum=5.0),
    "TRUCK_SPEED_LIMIT_MPH": env_float("TRUCK_SPEED_LIMIT_MPH", 65.0, minimum=0.0),
    "TRUCK_TARE_WEIGHT_LB": env_float("TRUCK_TARE_WEIGHT_LB", 35_000.0, minimum=0.0),
    "WEATHER_CACHE_TTL_S": env_int("WEATHER_CACHE_TTL_S", 30 * 60, minimum=0),
    "ROUTE_CACHE_TTL_S": env_int("ROUTE_CACHE_TTL_S", 6 * 60 * 60, minimum=0),
    "GEOCODE_CACHE_TTL_S": env_int("GEOCODE_CACHE_TTL_S", 24 * 60 * 60, minimum=0),
}
