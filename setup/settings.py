"""
Django settings for setup project.
"""

from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv
import os

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.getenv("SECRET_KEY", "django-insecure-jk-16z41q3(9kgc%!ts1wp#7v1ej-w=w@c9n#%yk9i%d)b!(jp")

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.getenv("DEBUG", "True") == "True"

ALLOWED_HOSTS = os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'django_filters',
    'corsheaders',
    'users',
    'mechanics',
    'service_requests',
    'support',
    'notifications',
    'promotions',
    'platformconfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'setup.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'setup.wsgi.application'


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}


# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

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
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

AUTH_USER_MODEL = 'users.CustomUser'


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.2/howto/static-files/

STATIC_URL = 'static/'

# Media files (user uploads)
MEDIA_URL = 'media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# Django REST Framework

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_FILTER_BACKENDS': (
        'django_filters.rest_framework.DjangoFilterBackend',
    ),
    'DEFAULT_PAGINATION_CLASS': 'setup.pagination.DefaultPagination',
    'PAGE_SIZE': 20,
}

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=60),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    # Off by default in simplejwt — without this, CustomUser.last_login never
    # updates on JWT login, since simplejwt doesn't call Django's session
    # login() (the only other thing that sends the user_logged_in signal).
    'UPDATE_LAST_LOGIN': True,
}

CORS_ALLOWED_ORIGINS = os.getenv(
    "CORS_ALLOWED_ORIGINS", "http://localhost:3000"
).split(",")


# Paystack (lead-fee payments)

# Live tracking routes (service_requests/routing.py). Both providers run on
# OpenStreetMap data, so there is no live traffic. Leave the provider's key/URL
# empty to turn road routing off: the map then draws a straight line instead.
ROUTING_PROVIDER = os.getenv("ROUTING_PROVIDER", "openrouteservice")  # or "valhalla"
OPENROUTESERVICE_API_KEY = os.getenv("OPENROUTESERVICE_API_KEY", "")
VALHALLA_URL = os.getenv("VALHALLA_URL", "")  # e.g. http://localhost:8002
# Scales the routing service's time to match real driving in Accra's traffic.
ROUTE_TIME_FACTOR = float(os.getenv("ROUTE_TIME_FACTOR", "1.0"))
# A trip's route is reused until the provider is this far off it, or this old.
ROUTE_OFF_ROUTE_METERS = int(os.getenv("ROUTE_OFF_ROUTE_METERS", "150"))
ROUTE_REFRESH_SECONDS = int(os.getenv("ROUTE_REFRESH_SECONDS", "300"))
ROUTE_MIN_SECONDS = int(os.getenv("ROUTE_MIN_SECONDS", "20"))

PAYSTACK_SECRET_KEY = os.getenv("PAYSTACK_SECRET_KEY", "")
PAYSTACK_PUBLIC_KEY = os.getenv("PAYSTACK_PUBLIC_KEY", "")
# A provider's rating is a weighted average: FOMEC's verification star counts as
# RATING_PRIOR_WEIGHT reviews of RATING_PRIOR_VALUE stars, so real ratings move it
# up gradually (with weight 5, ~15 five-star reviews to reach 4.0, ~35 for 4.5).
# One owner's repeat ratings of the same provider only count up to
# RATING_MAX_PER_OWNER times.
RATING_PRIOR_WEIGHT = 5
RATING_PRIOR_VALUE = Decimal("1")
RATING_MAX_PER_OWNER = 2

# STARTING values only: the live commission rate and owed-commission limit are
# edited in the admin (Platform settings) and read from the database. These are
# used once, to create that row.
# FOMEC's cut of every job, as a percentage of the amount the provider charges.
# In-app payments are split by Paystack so this is taken automatically; for cash
# jobs it is added to the provider's "owed" balance (see COMMISSION_OWED_LIMIT).
COMMISSION_PERCENT = Decimal("10")

# A provider whose unpaid commission reaches this (GHS) can't take new jobs until
# they settle it.
COMMISSION_OWED_LIMIT = Decimal("50.00")

# Where Paystack sends people back to after paying (the Next.js app).
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000")

# How long a request stays open to a provider before it lapses. Deliberately
# long: providers need time to read the request and judge whether they can do
# the job, and the UI shows elapsed time, not a countdown.
REQUEST_RESPONSE_WINDOW_MINUTES = 10

# How many providers hold a request at the same time (first to accept wins).
# Set to match REQUEST_MAX_CANDIDATES to offer it to everyone eligible at once -
# the fastest option; lower it to ask only the nearest few first, with the next
# in line stepping in when one declines or lapses.
REQUEST_OFFER_BATCH_SIZE = 10

# The most providers (nearest first, inside their own service radius) a single
# request is ever offered to.
REQUEST_MAX_CANDIDATES = 10

# Every request should reach at least this many providers. If fewer than this
# are inside their own service radius, the nearest available ones beyond it
# (up to REQUEST_FALLBACK_RADIUS_KM away) are added to make up the number.
# Set to 0 to only ever use providers whose own radius covers the customer.
REQUEST_MIN_CANDIDATES = 5
REQUEST_FALLBACK_RADIUS_KM = 50


# Email (password reset)
# By default DEBUG uses Django's console backend so nothing gets sent while
# developing; set USE_EMAIL_IN_DEV=1 to send real emails through SMTP even
# with DEBUG on (useful for testing the reset flow end-to-end locally).
USE_EMAIL_IN_DEV = os.getenv("USE_EMAIL_IN_DEV", "0") == "1"
if DEBUG and not USE_EMAIL_IN_DEV:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
else:
    EMAIL_BACKEND = os.getenv("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")

EMAIL_HOST = os.getenv("EMAIL_HOST", "")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "True") == "True"
EMAIL_USE_SSL = os.getenv("EMAIL_USE_SSL", "False") == "True"
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "FOMEC <no-reply@fomec.app>")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "")

# Used to build links back to the web app (e.g. inside password-reset emails).
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000")
