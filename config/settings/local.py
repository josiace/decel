"""Développement sur ta machine : SQLite, DEBUG actif, aucune configuration à faire."""
from .base import *  # noqa

DEBUG = True
SECRET_KEY = 'dev-only-not-a-secret'
ALLOWED_HOSTS = ['localhost', '127.0.0.1', '[::1]', 'testserver']
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': BASE_DIR / 'db.sqlite3'}}
EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# WhiteNoise sert les fichiers statiques directement depuis static/ en local.
WHITENOISE_USE_FINDERS = True
WHITENOISE_AUTOREFRESH = True
STATIC_ROOT.mkdir(exist_ok=True)
