from django.conf import settings
from django.urls import NoReverseMatch, reverse

from .navigation import NAV_ITEMS


def site(request):
    site_url = settings.SITE_URL.rstrip('/') or request.build_absolute_uri('/').rstrip('/')
    return {
        'SITE_NAME': settings.SITE_NAME,
        'SITE_TAGLINE': settings.SITE_TAGLINE,
        'SITE_DESCRIPTION': settings.SITE_DESCRIPTION,
        'SITE_KEYWORDS': settings.SITE_KEYWORDS,
        'SITE_LOCALE': settings.SITE_LOCALE,
        'SITE_LANGUAGE': settings.SITE_LANGUAGE,
        'SITE_URL': site_url,
        'CANONICAL_URL': request.build_absolute_uri(request.path),
        'SITE_OG_IMAGE': f"{site_url}/static/icons/icon-512.png",
        'SITE_TWITTER_HANDLE': '',
    }


def navigation(request):
    match = getattr(request, 'resolver_match', None)
    current = f"{match.namespace}:{match.url_name}" if match and match.namespace else (match.url_name if match else '')
    items = []
    user = getattr(request, 'user', None)
    is_creator = bool(user is not None and user.is_authenticated and (
        user.can_create_courses or user.can_create_exams or user.can_manage_catalog))
    for label, url_name, icon, section, *need in NAV_ITEMS:
        if need and ((need[0] == 'creator' and not is_creator) or (need[0] == 'learner' and is_creator)):
            continue
        try:
            url = reverse(url_name)
        except NoReverseMatch:
            continue
        items.append({'label': label, 'url': url, 'icon': icon, 'active': current in section})
    return {'NAV': items}


def appearance(request):
    from .models import appearance as load, site_css
    a = load()
    theme, accent = None, ''
    user = getattr(request, 'user', None)
    # Thème et accent personnels : réservés aux abonnés, et contrôlés ici à chaque page (pas seulement à l'enregistrement).
    if user is not None and user.is_authenticated and (user.theme_choice_id or user.accent_color):
        from billing.services import is_subscriber
        if is_subscriber(user):
            theme = user.theme_choice if user.theme_choice and user.theme_choice.is_selectable else None
            accent = user.accent_color
    return {'THEME_CSS': site_css(theme, accent), 'HOME_IMAGES': a['images'], 'HOME_ALTS': a['alts']}
