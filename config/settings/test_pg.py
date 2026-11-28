"""Tests sur PostgreSQL (le vrai moteur de production), pour le test de concurrence de l'argent.
Usage : DJANGO_SETTINGS_MODULE=config.settings.test_pg python manage.py test
Variables : PGHOST, PGPORT, PGUSER, PGPASSWORD (par défaut : socket local, port 5432)."""
import os

from .local import *  # noqa

DATABASES = {'default': {
    'ENGINE': 'django.db.backends.postgresql',
    'NAME': os.environ.get('PGDATABASE', 'decel2_test'),
    'USER': os.environ.get('PGUSER', 'postgres'),
    'PASSWORD': os.environ.get('PGPASSWORD', ''),
    'HOST': os.environ.get('PGHOST', ''),
    'PORT': os.environ.get('PGPORT', ''),
}}
