"""Mesure d'audience maison : aucune dépendance externe, aucune adresse IP conservée, respect de « Ne pas me suivre »."""
import hashlib
import logging
import re
from datetime import timedelta
from urllib.parse import urlparse

from django.conf import settings
from django.utils import timezone

from .models import Pageview, SearchQuery

log = logging.getLogger(__name__)

BOT = re.compile(r'bot|crawl|spider|slurp|preview|facebookexternalhit|headless|monitor|curl|wget|python-requests|uptimerobot', re.I)
SKIP_PREFIXES = ('/admin/', '/static/', '/fichiers/', '/contributeur/', '/gestion/', '/analyses/', '/sw.js', '/manifest',
                 '/robots.txt', '/sante', '/sitemap', '/examens/tentative/', '/portefeuille/', '/recharger/', '/mes-paiements/',
                 '/connexion/', '/inscription/', '/profil/', '/code-promo/')
RETENTION_DAYS = 180  # le tableau de bord montre au plus 90 jours ; 180 laisse de la marge sans saturer la base gratuite


def enabled():
    return getattr(settings, 'ANALYTICS_ENABLED', True)


def refused(request):
    """« Ne pas me suivre » (DNT) ou Global Privacy Control : on ne mesure rien."""
    return request.META.get('HTTP_DNT') == '1' or request.META.get('HTTP_SEC_GPC') == '1'


def visitor_hash(request):
    ip = (request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip() or request.META.get('REMOTE_ADDR', ''))
    ua = request.META.get('HTTP_USER_AGENT', '')
    raw = f'{timezone.localdate()}|{ip}|{ua}|{settings.SECRET_KEY}'
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def device_of(ua):
    ua = ua or ''
    if re.search(r'ipad|tablet', ua, re.I):
        return 'tablet'
    if re.search(r'mobi|android|iphone', ua, re.I):
        return 'mobile'
    return 'desktop'


def host_of(url, own_host):
    try:
        host = urlparse(url).netloc.lower().split(':')[0]
    except ValueError:
        return ''
    return '' if host == own_host else host[:100]


def record_pageview(request, response):
    if not enabled() or request.method != 'GET' or response.status_code != 200 or refused(request):
        return
    if not response.get('Content-Type', '').startswith('text/html'):
        return
    path = request.path
    if path.startswith(SKIP_PREFIXES):
        return
    user = getattr(request, 'user', None)
    if user is not None and user.is_authenticated and user.is_staff:
        return  # l'équipe ne fausse pas les chiffres
    ua = request.META.get('HTTP_USER_AGENT', '')
    if not ua or BOT.search(ua):
        return
    match = getattr(request, 'resolver_match', None)
    route = f'{match.namespace}:{match.url_name}' if match and match.namespace else (match.url_name if match else '')
    obj_type, obj_id = '', None
    if match and match.url_name == 'detail' and match.namespace in ('content', 'exams') and match.kwargs.get('pk'):
        obj_type, obj_id = ('exam' if match.namespace == 'exams' else 'content'), match.kwargs['pk']
    Pageview.objects.create(
        path=path[:200], route=route[:80], obj_type=obj_type, obj_id=obj_id, visitor=visitor_hash(request),
        user=user if user is not None and user.is_authenticated else None,
        referrer_host=host_of(request.META.get('HTTP_REFERER', ''), request.get_host().split(':')[0]),
        utm_source=request.GET.get('utm_source', '')[:60], utm_medium=request.GET.get('utm_medium', '')[:60],
        utm_campaign=request.GET.get('utm_campaign', '')[:60], device=device_of(ua))


def log_search(request, q, scope, results):
    if not enabled() or refused(request) or not q:
        return
    ua = request.META.get('HTTP_USER_AGENT', '')
    if not ua or BOT.search(ua):
        return
    try:
        user = request.user if request.user.is_authenticated and not request.user.is_staff else None
        if request.user.is_authenticated and request.user.is_staff:
            return
        SearchQuery.objects.create(q=q.strip().lower()[:100], scope=scope, results=results, user=user)
    except Exception:  # la mesure ne doit jamais casser une recherche
        log.exception('analytics: échec de log_search')


def purge(days=RETENTION_DAYS):
    cutoff = timezone.now() - timedelta(days=days)
    a = Pageview.objects.filter(created_at__lt=cutoff).delete()[0]
    b = SearchQuery.objects.filter(created_at__lt=cutoff).delete()[0]
    return a, b
