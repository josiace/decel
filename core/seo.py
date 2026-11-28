import json

from django.utils.safestring import mark_safe


def jsonld(data):
    """Données structurées (schema.org) prêtes à insérer dans une balise <script>, sans risque d'injection."""
    raw = json.dumps(data, ensure_ascii=False)
    return mark_safe(raw.replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026'))


def seo(description='', title='', og_type='website', noindex=False, structured_data=None):
    ctx = {'seo_description': description, 'seo_title': title, 'seo_type': og_type, 'seo_noindex': noindex}
    if structured_data:
        ctx['seo_jsonld'] = jsonld(structured_data)  # un objet, ou une liste d'objets
    return ctx


def breadcrumbs_ld(request, items):
    """Fil d'Ariane schema.org. items = [(libellé, chemin ou None)] ; None = la page courante."""
    base = request.build_absolute_uri('/').rstrip('/')
    out = []
    for i, (name, path) in enumerate(items, 1):
        url = request.build_absolute_uri(request.path) if path is None else base + path
        out.append({'@type': 'ListItem', 'position': i, 'name': name, 'item': url})
    return {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': out}
