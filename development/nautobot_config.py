
import os
import re

from nautobot.core.settings import *
#from nautobot.core.settings_func import is_truthy, parse_redis_connection

from nautobot.core.settings import REST_FRAMEWORK as NAUTOBOT_REST_FRAMEWORK




SECRET_KEY = "9.V$@Kxkc@@Kd@z<a/=.J-Y;rYc79<y@](9o9(L(*sS)Q+ud5P"

INSTALLATION_METRICS_ENABLED = False
DEBUG = True  # Set True for local dev only
ALLOWED_HOSTS = ["*"]  # Adjust for your environment


DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': 'nautobot',
        'USER': 'nautobot',
        'PASSWORD': 'nautobot',
        'HOST': 'db',
        'PORT': 5432,
    }
}

PLUGINS = [
            "nautobot_golden_config",
            "nautobot_plugin_nornir",
            "nautobot_device_onboarding",
            "nautobot_ssot"
]
AUTH_USER_MODEL = "users.User"

PLUGINS_CONFIG={
               "nautobot_plugin_nornir": {
                   "nornir_settings" : {
                       "credentials": "nautobot_plugin_nornir.plugins.credentials.nautobot_secrets.CredentialsNautobotSecrets",
                      },
                   },
               "nautobot_golden_config": {
                   "enable_backup": True,
                   "enable_compliance": True,
                },
               
               "nautobot_device_onboarding": {
                    "create_platform_if_missing": True,
                    "create_manufacturer_if_missing": True,
                    "create_device_type_if_missing": True,
                    "create_device_role_if_missing": True,
                    "default_device_role": "network",
                    "platform_map": {
                        "cisco_ios": "ios",
                        "cisco_catalyst": "ios",
                        "hp_procurve": "aruba-lab",
                        "aruba_os": "aruba-lab",
                        "hp_comware": "aruba-lab",
                    },
                },
                "nautobot_ssot": {
                    "enable_solarwinds": True,
                    "enable_meraki": True,
                },
        }

#PLUGINS_CONFIG = {
#    'nautobot_plugin_example': {
#        'example_setting': True,
#    },
#}

MIDDLEWARE += [
    # "nautobot.core.middleware.SanitizePostMiddleware",
    # "nautobot.core.middleware.SecurityHeadersMiddleware",
    "nautobot.core.middleware.BlockHttpMethodsMiddleware",
    "nautobot.core.middleware.GlobalRateLimitMiddleware",
    "django_session_timeout.middleware.SessionTimeoutMiddleware"
]

GLOBAL_RATE_LIMIT = {
    "rate": "100/m",
    "burst": 100,
}

GLOBAL_RATE_LIMITS = {
    "anonymous": "100/m",
    "authenticated": "300/m",
}

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": "redis://redis:6379/0",
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
        }
    }
}

# --------------------
# Celery / Redis
# --------------------
CELERY_BROKER_URL = "redis://redis:6379/0"
CELERY_RESULT_BACKEND = "django-db"

CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_RESULT_ACCEPT_CONTENT = ["json"]
CELERY_TASK_ALWAYS_EAGER = False

CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_SEND_SENT_EVENT = True
CELERY_SEND_TASK_EVENTS = True
CELERY_SEND_EVENTS = True
CELERY_WORKER_SEND_TASK_EVENTS = True
DJANGO_CELERY_RESULTS_TASK_ID_MAX_LENGTH = 191
DJANGO_CELERY_RESULTS_GROUP_ID_MAX_LENGTH = 191



# CACHES = {
#     "default": {
#         "BACKEND": "django_redis.cache.RedisCache",
#         "LOCATION": "redis://redis:6379/1",
#         "OPTIONS": {
#             "CLIENT_CLASS": "django_redis.client.DefaultClient",
#         }
#     }
# }


INSTALLED_APPS += [
    "django_session_timeout",
    'django_password_validators',
    'django_password_validators.password_history',
   #  "django_celery_results", 
]

# Where Nautobot stores user session data.
SESSION_ENGINE = "django.contrib.sessions.backends.db"
# Set session cookie age to 15 minutes (900 seconds)
SESSION_COOKIE_AGE = 900
# Update the session cookie on every request to track inactivity
SESSION_SAVE_EVERY_REQUEST = True


REST_FRAMEWORK = {
    **NAUTOBOT_REST_FRAMEWORK,
}

# User Account Config
ACCOUNT_EMAIL_REQUIRED = True
ACCOUNT_EMAIL_UNIQUE = True
# ACCOUNT_EMAIL_VERIFICATION = "mandatory"
# LOGIN_ATTEMPTS_LIMIT = 5
# LOGIN_ATTEMPTS_TIMEOUT = 300
PASSWORD_VALIDATION_ENABLED = True

PASSWORD_HISTORY_COUNT = 5 # Number of previous passwords to remember for each user
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        "NAME": "nautobot.custom_validators.password.AlphanumericPasswordValidator",
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
    {
        'NAME': 'django_password_validators.password_history.password_validation.UniquePasswordsValidator',
        'OPTIONS': {
            'last_passwords': 5,
        }
    },
]

# Keep Markdown safe
MARKDOWN_SAFE_MODE = True

# HTTPS enforcement
SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Use secure cookies (only sent over HTTPS)
SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", True)
CSRF_COOKIE_SECURE = os.getenv("CSRF_COOKIE_SECURE", True)

# Extra hardening
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False  # must remain False for JS access

# Custom branding for logo
BRANDING_FILEPATHS = {
    "logo": "img/hcl_logo.png",
    "favicon": "img/favicon.ico"
}


EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"

EMAIL_HOST = "smtp.gmail.com"
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_USE_SSL = False

EMAIL_HOST_USER = "avinash.jecrc@gmail.com"
EMAIL_HOST_PASSWORD = "bmbv yztf qwnt yomx"

DEFAULT_FROM_EMAIL = "Nautobot <avinash.jecrc@gmail.com>"

BRANDING_TITLE = os.getenv("NAUTOBOT_BRANDING_TITLE", "HCLTech AI Force NetOps Platform")
