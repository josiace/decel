import hashlib
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from .models import appearance
from .seo import seo
from django.http import HttpResponse
from django.urls import reverse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.views.decorators.cache import never_cache


FAQ = [
    ("DECEL est-il gratuit ?", "L'inscription est gratuite et une partie des cours est gratuite. Les autres contenus se débloquent avec des DC (DECEL Coins) ou un abonnement."),
    ("Qu'est-ce qu'un DC ?", "Le DC (DECEL Coin) est la monnaie de la plateforme. Tu l'obtiens en rechargeant par Orange Money, Moov ou Wave, avec un code promo ou en récompense de ton activité."),
    ("Puis-je réviser sans connexion ?", "Oui. DECEL s'installe sur le téléphone comme une application (PWA) et tes PDF enregistrés restent lisibles hors ligne."),
    ("Les examens sont-ils corrigés ?", "Oui. Chaque QCM (questions à choix multiples) est corrigé avec une explication, et tes erreurs sont regroupées pour que tu les retravailles."),
    ("Pour quelles facultés et années ?", "Les contenus sont classés par faculté, classe et matière. Choisis ta faculté dans « Apprendre » pour retrouver ton programme."),
    ("Qui écrit les cours ?", "Des enseignants et des contributeurs validés par l'équipe DECEL, avec l'autorisation des auteurs des cours."),
]


def home(request):
    if request.user.is_authenticated:
        return redirect('accounts:accueil')
    base = request.build_absolute_uri('/').rstrip('/')
    ld = [
        {'@context': 'https://schema.org', '@type': 'WebSite', 'name': settings.SITE_NAME, 'url': base + '/', 'inLanguage': 'fr',
         'description': settings.SITE_DESCRIPTION},
        {'@context': 'https://schema.org', '@type': 'EducationalOrganization', 'name': settings.SITE_NAME, 'url': base + '/',
         'logo': base + '/static/icons/icon-512.png', 'areaServed': 'Afrique francophone'},
        faq_ld(),
    ]
    ld[0]['potentialAction'] = {'@type': 'SearchAction', 'target': base + reverse('content:list') + '?q={search_term_string}',
                                'query-input': 'required name=search_term_string'}
    ctx = seo(settings.SITE_DESCRIPTION, 'DECEL : cours, TD et examens QCM corrigés pour réussir', structured_data=ld)
    ctx['faq'] = FAQ
    ctx.update(home_data())
    from django.contrib.staticfiles import finders
    from django.templatetags.static import static
    imgs = appearance()['images']
    if imgs.get('hero'):
        ctx['hero_photo'] = imgs['hero']
    else:
        for name in ('img/hero-student.webp', 'img/hero-student.jpg'):   # ou déposer le fichier dans static/img/
            if finders.find(name):
                ctx['hero_photo'] = static(name)
                break
    return render(request, 'home.html', ctx)


def home_data():
    """Vrais chiffres et vrais contenus pour la page d'accueil publique (jamais de chiffres inventés)."""
    from catalog.models import Subject, Track
    from content.models import Content
    from exams.models import Exam
    published = Content.objects.filter(status=Content.Status.PUBLISHED).exclude(kind=Content.Kind.CORRECTION)
    n_contents, n_exams = published.count(), Exam.objects.filter(status=Exam.Status.PUBLISHED).count()
    track_ids = published.exclude(grade_level__track=None).values_list('grade_level__track', flat=True)
    live_tracks = Track.objects.filter(is_active=True, pk__in=track_ids).order_by('order', 'name')
    tracks = list(live_tracks) or list(Track.objects.filter(is_active=True).order_by('order', 'name')[:6])
    return {
        'tracks': tracks,
        'latest_contents': list(published.select_related('subject', 'grade_level').order_by('-published_at', '-pk')[:6]),
        'latest_exams': list(Exam.objects.filter(status=Exam.Status.PUBLISHED).select_related('subject').order_by('-published_at', '-pk')[:4]),
        'accessible': [],
        'stats': {'contents': n_contents, 'exams': n_exams, 'subjects': Subject.objects.filter(is_active=True).count()}
                 if n_contents >= 10 else None,
    }


def faq_ld():
    return {'@context': 'https://schema.org', '@type': 'FAQPage',
            'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in FAQ]}


def how_it_works(request):
    ctx = seo("Comment fonctionne DECEL : choisir sa faculté, lire les cours, s'entraîner avec des QCM corrigés, recharger en DC et réviser hors ligne.",
              'Comment ça marche — DECEL', structured_data=faq_ld())
    ctx['faq'] = FAQ
    return render(request, 'how_it_works.html', ctx)


def privacy(request):
    ctx = seo("Quelles données DECEL collecte, pourquoi, combien de temps, et comment les refuser.", 'Confidentialité et données — DECEL')
    return render(request, 'privacy.html', ctx)


@lru_cache(maxsize=1)
def asset_version():
    """Empreinte des fichiers CSS/JS : elle change à chaque mise à jour du site, ce qui renouvelle le cache du service worker."""
    h = hashlib.md5()
    root = Path(settings.BASE_DIR) / 'static'
    for sub in ('css', 'js'):
        for f in sorted((root / sub).rglob('*')):
            if f.is_file():
                st = f.stat()
                h.update(f'{f.relative_to(root)}:{st.st_size}:{int(st.st_mtime)}'.encode())
    return h.hexdigest()[:10]


@never_cache
def service_worker(request):
    """Le service worker doit être servi à la racine pour contrôler tout le site."""
    resp = HttpResponse(render_to_string('sw.js', {'asset_version': asset_version()}, request=request), content_type='application/javascript')
    resp['Service-Worker-Allowed'] = '/'
    resp['Cache-Control'] = 'no-cache'
    return resp


def manifest(request):
    return HttpResponse(render_to_string('manifest.webmanifest', request=request),
                        content_type='application/manifest+json')


def offline(request):
    return render(request, 'offline.html')


def error_404(request, exception=None):
    return render(request, 'errors/404.html', status=404)


def error_500(request):
    return render(request, 'errors/500.html', status=500)


def health(request):
    """Point de contrôle pour UptimeRobot : répond « ok » si le site ET la base répondent.

    Il interroge vraiment la base : cela réveille le serveur gratuit et empêche aussi la base
    (Supabase) d'être mise en pause pour inactivité. Aucun détail technique n'est exposé.
    """
    from django.db import connection
    try:
        with connection.cursor() as cur:
            cur.execute('SELECT 1')
            cur.fetchone()
    except Exception:
        return HttpResponse('erreur', status=503, content_type='text/plain')
    resp = HttpResponse('ok', content_type='text/plain')
    resp['Cache-Control'] = 'no-store'
    return resp


def robots_txt(request):
    base = request.build_absolute_uri('/').rstrip('/')
    private = ['/admin/', '/portefeuille/', '/recharger/', '/mes-paiements/', '/fichiers/', '/contributeur/', '/messages/', '/notifications/', '/annonces/', '/connexion/',
               '/inscription/', '/profil/', '/accueil/', '/analyses/', '/gestion/', '/code-promo/', '/progres/', '/classement/',
               '/catalogue/', '/hors-ligne/', '/sante', '/inviter/', '/invitation/', '/partage/', '/examens/tentative/', '/examens/mes-erreurs/']
    lines = ['User-agent: *', 'Allow: /'] + [f'Disallow: {p}' for p in private] + [
        'Disallow: /apprendre/?', 'Disallow: /examens/?', f'Sitemap: {base}/sitemap.xml']
    return HttpResponse('\n'.join(lines) + '\n', content_type='text/plain')


def home_image(request, slot):
    """Sert une image de la page d'accueil enregistrée dans la base (cache long : l'adresse change avec ?v=)."""
    from django.http import Http404, HttpResponse
    from .models import HomeImage
    img = HomeImage.objects.filter(slot=slot).first()
    if not img or not bytes(img.data or b''):
        raise Http404()
    resp = HttpResponse(bytes(img.data), content_type='image/webp')
    resp['Cache-Control'] = 'public, max-age=31536000, immutable'
    return resp
