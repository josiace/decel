"""Réglages communs à tous les environnements.

Les valeurs propres à l'environnement (clé secrète, base de données, hôtes)
sont dans local.py et prod.py. Les règles métier chiffrées (prix, XP, commissions)
seront dans decel_rules.py quand les apps concernées arriveront.
"""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.sitemaps',
    'core',
    'analytics',
    'accounts',
    'catalog',
    'wallet',
    'content',
    'exams',
    'imports',
    'engagement',
    'billing',
    'insights',
    'promo',
    'inbox',
    'api',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.middleware.gzip.GZipMiddleware',  # pages HTML 3 à 4 fois plus légères sur réseau lent
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'analytics.middleware.PageviewMiddleware',
]

ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'

TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [BASE_DIR / 'templates'],
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.debug',
        'django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
        'core.context_processors.site',
        'core.context_processors.appearance',
        'core.context_processors.navigation',
        'wallet.context_processors.balance',
        'inbox.context_processors.inbox',
    ]},
}]

AUTH_USER_MODEL = 'accounts.User'
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]
LOGIN_URL = 'accounts:login'
LOGIN_REDIRECT_URL = 'accounts:accueil'
LOGOUT_REDIRECT_URL = 'core:home'

LANGUAGE_CODE = 'fr'
TIME_ZONE = 'Africa/Bamako'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
# Fichiers de contenu : jamais servis directement, seulement par une vue qui vérifie les droits.
PRIVATE_MEDIA_ROOT = BASE_DIR / 'private_media'
MAX_UPLOAD_MB = 25

# Compression automatique des PDF à l'envoi (voir core/pdfopt.py)
PDF_COMPRESS = True
PDF_MIN_SIZE_KB = 500          # en dessous, inutile de compresser
PDF_MIN_GAIN_PERCENT = 10      # gain minimum pour remplacer l'original
PDF_TIMEOUT_SECONDS = 25       # au-delà, on garde l'original (le serveur web ne doit pas bloquer)
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
FILE_UPLOAD_PERMISSIONS = 0o640
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Les PDF sont affichés dans l'application (lecteur intégré) : même origine autorisée.
X_FRAME_OPTIONS = 'SAMEORIGIN'

SITE_NAME = 'DECEL'
SITE_TAGLINE = "Apprendre, s'entraîner, réussir"
SITE_DESCRIPTION = "Cours, TD et examens QCM corrigés pour les élèves et étudiants d'Afrique francophone. Fonctionne sur téléphone, même avec une connexion lente."
SITE_KEYWORDS = 'cours, TD, examens, QCM, révision, Mali, Afrique francophone'
SITE_LOCALE = 'fr_FR'
SITE_LANGUAGE = 'fr'
SITE_URL = ''

# Mesure d'audience maison (voir analytics/). Mettre False pour tout désactiver.
ANALYTICS_ENABLED = True
