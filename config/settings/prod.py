"""Production (Render) : tout vient des variables d'environnement. Rien n'a de valeur par défaut dangereuse."""
import dj_database_url
from decouple import Csv, config

from .base import *  # noqa

DEBUG = False
SECRET_KEY = config('SECRET_KEY')  # obligatoire : le démarrage échoue s'il manque
ALLOWED_HOSTS = config('ALLOWED_HOSTS', cast=Csv())
CSRF_TRUSTED_ORIGINS = config('CSRF_TRUSTED_ORIGINS', default='', cast=Csv())
DATABASES = {'default': dj_database_url.config(env='DATABASE_URL', conn_max_age=600, ssl_require=config('DB_SSL', default=True, cast=bool))}
SITE_URL = config('SITE_URL', default='')

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
}

SECURE_SSL_REDIRECT = config('SECURE_SSL_REDIRECT', default=True, cast=bool)
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_CONTENT_TYPE_NOSNIFF = True
