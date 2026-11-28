import mimetypes
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from catalog.models import Country, GradeLevel, Subject
from core.seo import breadcrumbs_ld, seo

from . import services
from .models import Completion, Content, Purchase, Review
from .services import ContentError

PAGE_SIZE = 12


def _int(value):
    return int(value) if value and value.isdigit() else None


def content_list(request):
    if not request.GET:
        from . import browse
        return browse.landing(request)
    qs = (Content.objects.filter(status=Content.Status.PUBLISHED)
          .select_related('subject', 'author', 'grade_level', 'grade_level__track')
          .annotate(rating_avg=Avg('reviews__rating'), rating_count=Count('reviews', distinct=True)))
    q = (request.GET.get('q') or '').strip()[:100]
    kind = request.GET.get('type', '')
    price = request.GET.get('prix', '')
    subject, country, grade = (_int(request.GET.get(k)) for k in ('matiere', 'pays', 'niveau'))
    untagged = request.GET.get('sans_niveau') == '1'
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
    if kind in Content.Kind.values and kind != Content.Kind.CORRECTION:
        qs = qs.filter(kind=kind)
    if price == 'gratuit':
        qs = qs.filter(price_dc=0)
    elif price == 'payant':
        qs = qs.filter(price_dc__gt=0)
    if subject:
        qs = qs.filter(subject_id=subject)
    if country:
        qs = qs.filter(Q(country_id=country) | Q(country__isnull=True))
    if grade:
        qs = qs.filter(Q(grade_level_id=grade) | Q(grade_level__isnull=True))
    if untagged:
        qs = qs.filter(grade_level__isnull=True)
    # Les corrigés se trouvent depuis leur TD : ils ne polluent pas la liste.
    if kind != Content.Kind.CORRECTION:
        qs = qs.exclude(kind=Content.Kind.CORRECTION)
    qs = qs.order_by('-published_at', '-pk')
    page = Paginator(qs, PAGE_SIZE).get_page(request.GET.get('page'))
    if q and not request.GET.get('page'):
        from analytics.services import log_search
        log_search(request, q, 'content', page.paginator.count)
    params = request.GET.copy()
    params.pop('page', None)
    ctx = {
        'page': page, 'accessible': services.access_ids(request.user, list(page.object_list)),
        'subjects': Subject.objects.filter(is_active=True), 'countries': Country.objects.filter(is_active=True),
        'grades': GradeLevel.objects.filter(is_active=True).select_related('track'),
        'f': {'q': q, 'type': kind, 'prix': price, 'matiere': subject, 'pays': country, 'niveau': grade},
        'querystring': params.urlencode(),
        'filtered': bool(q or kind or price or subject or country or grade),
    }
    ctx.update(seo("Cours et TD pour réviser et réussir, gratuits ou payants en DC. Filtre par matière, pays et niveau.",
                   'Cours et TD — DECEL', noindex=True))
    return render(request, 'content/list.html', ctx)


def _visible_or_404(user, content):
    if content.status == Content.Status.PUBLISHED:
        return
    if user.is_authenticated and services.can_access(user, content):
        return
    raise Http404()


def detail(request, pk, slug):
    content = get_object_or_404(Content.objects.select_related('subject', 'author', 'country', 'grade_level', 'grade_level__track', 'td', 'td__course', 'course', 'chapter'), pk=pk)
    _visible_or_404(request.user, content)
    if slug != content.slug:
        return redirect(content.get_absolute_url(), permanent=True)
    user = request.user
    has_access = services.can_access(user, content) or (content.kind == Content.Kind.VIDEO and content.status == Content.Status.PUBLISHED)
    reviews = list(content.reviews.select_related('user')[:10])
    stats = content.reviews.aggregate(avg=Avg('rating'), n=Count('id'))
    ctx = {
        'content': content, 'has_access': has_access,
        'is_author': user.is_authenticated and content.author_id == user.pk,
        'corrections': content.corrections.filter(status=Content.Status.PUBLISHED) if content.kind in (Content.Kind.TD, Content.Kind.PAST_PAPER) else [],
        'linked_items': content.linked_items.filter(status=Content.Status.PUBLISHED, kind=Content.Kind.TD).select_related('subject') if content.kind == Content.Kind.COURSE else [],
        'videos': content.linked_items.filter(status=Content.Status.PUBLISHED, kind=Content.Kind.VIDEO) if content.kind == Content.Kind.COURSE else [],
        'summaries': content.linked_items.filter(status=Content.Status.PUBLISHED, kind=Content.Kind.SUMMARY) if content.kind == Content.Kind.COURSE else [],
        'linked_exams': content.linked_exams.filter(status='published').select_related('subject') if content.kind == Content.Kind.COURSE else [],
        'reviews': reviews, 'rating_avg': stats['avg'], 'rating_count': stats['n'],
        'my_review': Review.objects.filter(user=user, content=content).first() if user.is_authenticated else None,
        'completed': user.is_authenticated and Completion.objects.filter(user=user, content=content).exists(),
    }
    crumbs_ld = [('Apprendre', '/apprendre/')]
    if content.grade_level_id:
        if content.grade_level.track_id:
            crumbs_ld.append((content.grade_level.track.name, content.grade_level.track.get_absolute_url()))
        crumbs_ld.append((content.grade_level.name, content.grade_level.get_absolute_url()))
    if content.chapter_id:
        crumbs_ld.append((content.chapter.label, content.chapter.get_absolute_url()))
    crumbs_ld.append((content.title, None))
    desc = content.description or content.excerpt or f'{content.get_kind_display()} de {content.subject.name}'
    ctx['preview'] = '' if has_access else content.excerpt
    ctx.update(seo(desc[:155], f'{content.title} — {content.subject.name} — DECEL', og_type='article',
                   noindex=content.status != Content.Status.PUBLISHED, structured_data=[breadcrumbs_ld(request, crumbs_ld), {
                       '@context': 'https://schema.org', '@type': 'LearningResource', 'name': content.title,
                       'description': (content.description or content.title)[:300], 'inLanguage': 'fr',
                       'learningResourceType': content.get_kind_display(), 'about': content.subject.name,
                       'isAccessibleForFree': content.is_free, 'author': {'@type': 'Person', 'name': content.author.first_name},
                       'educationalLevel': content.grade_level.name if content.grade_level else None,
                       'dateModified': content.updated_at.date().isoformat(),
                       'datePublished': content.published_at.date().isoformat() if content.published_at else None}]
                   + ([{'@context': 'https://schema.org', '@type': 'VideoObject', 'name': content.title, 'description': (content.description or content.title)[:300],
                        'thumbnailUrl': content.thumbnail_url, 'embedUrl': f'https://www.youtube-nocookie.com/embed/{content.youtube_id}',
                        'contentUrl': content.watch_url, 'inLanguage': 'fr', 'isAccessibleForFree': True,
                        'uploadDate': (content.published_at or content.created_at).date().isoformat()}] if content.kind == Content.Kind.VIDEO and content.youtube_id else [])))
    return render(request, 'content/detail.html', ctx)


@login_required
def read(request, pk):
    content = get_object_or_404(Content.objects.select_related('td', 'td__course', 'course'), pk=pk)
    if content.status == Content.Status.DRAFT and not services.can_access(request.user, content):
        raise Http404()
    if not services.can_access(request.user, content):
        messages.error(request, "Débloque ce contenu pour le lire.")
        return redirect(content.get_absolute_url())
    return render(request, 'content/read.html', {
        'content': content, 'completed': Completion.objects.filter(user=request.user, content=content).exists(),
        'is_author': content.author_id == request.user.pk})


CONTENT_TYPES = {'.pdf': 'application/pdf', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png',
                 '.webp': 'image/webp'}


@login_required
def serve_file(request, pk):
    """Seul chemin d'accès aux fichiers : les droits sont vérifiés à chaque requête."""
    content = get_object_or_404(Content, pk=pk)
    if not services.can_access(request.user, content) or not content.file:
        raise Http404()
    ext = content.file_ext
    inline = ext in CONTENT_TYPES
    ctype = CONTENT_TYPES.get(ext) or mimetypes.guess_type(content.file.name)[0] or 'application/octet-stream'
    resp = FileResponse(content.file.open('rb'), content_type=ctype)
    resp['Content-Disposition'] = f'{"inline" if inline else "attachment"}; filename="{content.slug}{ext}"'
    resp['X-Content-Type-Options'] = 'nosniff'
    resp['Cache-Control'] = 'private, max-age=0, must-revalidate'
    if ext != '.pdf':
        resp['Content-Security-Policy'] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
    return resp


@login_required
@require_POST
def purchase(request, pk):
    content = get_object_or_404(Content, pk=pk)
    try:
        _, created = services.purchase(request.user, content)
    except ContentError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, 'Contenu débloqué. Bonne lecture !' if created else 'Tu as déjà débloqué ce contenu.')
    return redirect(content.get_absolute_url())


@login_required
@require_POST
def complete(request, pk):
    content = get_object_or_404(Content, pk=pk)
    try:
        created = services.mark_completed(request.user, content)
    except ContentError as exc:
        messages.error(request, str(exc))
    else:
        if created:
            messages.success(request, 'Bravo, contenu terminé !')
    return redirect(content.get_absolute_url())


@login_required
@require_POST
def review(request, pk):
    content = get_object_or_404(Content, pk=pk)
    try:
        rating = int(request.POST.get('rating', ''))
    except ValueError:
        rating = 0
    try:
        services.save_review(request.user, content, rating, request.POST.get('comment', ''))
    except ContentError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, 'Merci pour ton avis.')
    return redirect(content.get_absolute_url())
