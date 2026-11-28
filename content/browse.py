"""Parcours « Apprendre » : Faculté > Classe > Matière > Chapitre. Chaque page affiche son chemin complet."""
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from catalog.models import GradeLevel, Subject, Track
from core.seo import breadcrumbs_ld, seo
from exams.models import Chapter, Exam

from . import services
from .models import Content

PUBLISHED = Content.Status.PUBLISHED
HUB_PAGE_SIZE = 20


def _crumbs(*items):
    """items = [(libellé, url ou None)] ; la racine « Apprendre » est ajoutée."""
    return [('Apprendre', 'content:list')] + list(items)


def _published_contents():
    return Content.objects.filter(status=PUBLISHED)


def _counts_by_grade(grade_ids=None):
    """{grade_id: nombre de contenus + examens publiés}."""
    out = {}
    c = _published_contents().exclude(grade_level=None)
    e = Exam.objects.filter(status=Exam.Status.PUBLISHED).exclude(grade_level=None)
    if grade_ids is not None:
        c, e = c.filter(grade_level_id__in=grade_ids), e.filter(grade_level_id__in=grade_ids)
    for qs in (c.exclude(kind=Content.Kind.CORRECTION), e):
        for row in qs.values('grade_level_id').annotate(n=Count('id')):
            out[row['grade_level_id']] = out.get(row['grade_level_id'], 0) + row['n']
    return out


def landing(request):
    """Accueil d'Apprendre : les facultés, puis les classes sans faculté."""
    counts = _counts_by_grade()
    tracks = []
    for t in Track.objects.filter(is_active=True):
        grades = list(t.grades.filter(is_active=True))
        n = sum(counts.get(g.pk, 0) for g in grades)
        if n or grades:
            tracks.append({'track': t, 'years': len(grades), 'n': n})
    loose = [g for g in GradeLevel.objects.filter(is_active=True, track=None) if counts.get(g.pk)]
    untagged = (_published_contents().filter(grade_level=None).exclude(kind=Content.Kind.CORRECTION).count()
                + Exam.objects.filter(status=Exam.Status.PUBLISHED, grade_level=None).count())
    ctx = {'tracks': tracks, 'loose': loose, 'counts': counts, 'untagged': untagged}
    ctx.update(_one_screen(request, tracks, loose))
    ctx.update(seo("Cours, TD, résumés et examens corrigés classés par faculté, classe et matière : médecine, pharmacie et plus. Révise sur téléphone, même hors ligne.", 'Apprendre : cours, TD et examens par faculté — DECEL',
                   structured_data={'@context': 'https://schema.org', '@type': 'CollectionPage', 'name': 'Apprendre', 'inLanguage': 'fr'}))
    return render(request, 'content/browse_landing.html', ctx)


def _one_screen(request, tracks, loose):
    """Faculté, classe et matières sur un seul écran : choix par puces, matières de la classe choisie."""
    grade = None
    wanted_grade = request.GET.get('c', '')
    wanted_track = request.GET.get('f', '')
    candidates = [g for t in tracks for g in t['track'].grades.filter(is_active=True)] + list(loose)
    if wanted_grade.isdigit():
        grade = next((g for g in candidates if g.pk == int(wanted_grade)), None)
    if grade is None and not wanted_grade and not wanted_track:
        mine = getattr(request.user, 'grade_level', None) if request.user.is_authenticated else None
        grade = mine if mine in candidates else None
    selected_track = None
    if grade is not None and grade.track_id:
        selected_track = next((t['track'] for t in tracks if t['track'].pk == grade.track_id), None)
    elif wanted_track:
        selected_track = next((t['track'] for t in tracks if t['track'].slug == wanted_track), None)
    if selected_track is None and grade is None and tracks:
        selected_track = tracks[0]['track']
    grades = list(selected_track.grades.filter(is_active=True)) if selected_track else []
    if grade is None and grades and request.GET.get('c') is None:
        grade = grades[0]
    return {'sel_track': selected_track, 'sel_grade': grade, 'sel_grades': grades,
            'sel_rows': _subject_rows(grade) if grade else []}


def track(request, slug):
    t = get_object_or_404(Track, slug=slug, is_active=True)
    grades = list(t.grades.filter(is_active=True))
    counts = _counts_by_grade([g.pk for g in grades])
    ctx = {'track': t, 'rows': [{'grade': g, 'n': counts.get(g.pk, 0)} for g in grades],
           'crumbs': _crumbs((t.name, None))}
    ctx.update(seo(f'{t.name} : choisis ta classe pour retrouver cours, TD, résumés et examens corrigés, classés par matière.', f'{t.name} : cours, TD et examens par année — DECEL',
                   noindex=not any(r['n'] for r in ctx['rows']), structured_data=breadcrumbs_ld(request, [('Apprendre', '/apprendre/'), (t.name, None)])))
    return render(request, 'content/browse_track.html', ctx)


def _subject_rows(grade):
    rows = {}
    for kind_label, qs in (('contents', _published_contents().filter(grade_level=grade).exclude(kind=Content.Kind.CORRECTION)),
                           ('exams', Exam.objects.filter(status=Exam.Status.PUBLISHED, grade_level=grade))):
        for r in qs.values('subject_id').annotate(n=Count('id')):
            d = rows.setdefault(r['subject_id'], {'contents': 0, 'exams': 0})
            d[kind_label] = r['n']
    subjects = {s.pk: s for s in Subject.objects.filter(pk__in=rows)}
    return sorted(({'subject': subjects[k], **v, 'n': v['contents'] + v['exams']} for k, v in rows.items()),
                  key=lambda r: r['subject'].name.lower())


def grade(request, pk, slug):
    g = get_object_or_404(GradeLevel.objects.select_related('track'), pk=pk, is_active=True)
    if slug != g.slug:
        return redirect(g.get_absolute_url(), permanent=True)
    crumbs = [(g.track.name, g.track.get_absolute_url())] if g.track_id else []
    ctx = {'grade': g, 'rows': _subject_rows(g), 'crumbs': _crumbs(*crumbs, (g.name, None))}
    subjects = ', '.join(r['subject'].name for r in ctx['rows'][:6])
    crumbs_ld = [('Apprendre', '/apprendre/')] + ([(g.track.name, g.track.get_absolute_url())] if g.track_id else []) + [(g.name, None)]
    ctx.update(seo((f'{g} : cours, TD, résumés et examens corrigés' + (f' en {subjects}.' if subjects else '.'))[:158],
                   f'{g} : matières, cours et examens — DECEL', noindex=not ctx['rows'],
                   structured_data=breadcrumbs_ld(request, crumbs_ld)))
    return render(request, 'content/browse_grade.html', ctx)


def _group(items, exams):
    """Regroupe contenus et examens publiés par chapitre.

    Un contenu appartient au chapitre qu'on lui a donné ; à défaut, à celui de son cours lié (anciennes données).
    -> ({chapter_id: entry}, [contenus sans chapitre], [examens sans chapitre])"""
    corrections = {}
    for c in items:
        if c.kind == Content.Kind.CORRECTION:
            corrections.setdefault(c.td_id, []).append(c)
    entries, loose, loose_exams = {}, [], []

    def entry(chapter):
        return entries.setdefault(chapter.pk, {'chapter': chapter, 'lessons': [], 'summaries': [], 'tds': [], 'videos': [], 'exams': []})

    for c in items:
        if c.kind in (Content.Kind.CORRECTION, Content.Kind.PAST_PAPER):
            continue
        chapter = c.chapter or (c.course.chapter if c.course_id and c.course.chapter_id else None)
        if chapter is None:
            if c.kind == Content.Kind.TD:
                c.corrections_list = corrections.get(c.pk, [])
            loose.append(c)
            continue
        e = entry(chapter)
        if c.kind == Content.Kind.COURSE:
            e['lessons'].append(c)
        elif c.kind == Content.Kind.SUMMARY:
            e['summaries'].append(c)
        elif c.kind == Content.Kind.TD:
            c.corrections_list = corrections.get(c.pk, [])
            e['tds'].append(c)
        elif c.kind == Content.Kind.VIDEO:
            e['videos'].append(c)
    for x in exams:
        chapter = x.chapter or (x.course.chapter if x.course_id and x.course.chapter_id else None)
        (entry(chapter)['exams'].append(x) if chapter else loose_exams.append(x))
    return entries, loose, loose_exams


def hub(request, pk, slug, subject_slug):
    """Une matière dans une classe : la liste numérotée des chapitres (avec ce que chacun contient), puis les anciens sujets."""
    g = get_object_or_404(GradeLevel.objects.select_related('track'), pk=pk, is_active=True)
    subject = get_object_or_404(Subject, slug=subject_slug, is_active=True)
    items = list(_published_contents().filter(grade_level=g, subject=subject)
                 .select_related('subject', 'grade_level', 'grade_level__track', 'author', 'chapter', 'course', 'course__chapter').order_by('title'))
    exams = list(Exam.objects.filter(status=Exam.Status.PUBLISHED, grade_level=g, subject=subject)
                 .select_related('subject', 'chapter', 'course', 'course__chapter').order_by('title'))
    if not items and not exams:
        raise Http404()
    papers = [c for c in items if c.kind == Content.Kind.PAST_PAPER]
    papers.sort(key=lambda c: (c.academic_year, c.session), reverse=True)
    corrections = {}
    for c in items:
        if c.kind == Content.Kind.CORRECTION:
            corrections.setdefault(c.td_id, []).append(c)
    for c in papers:
        c.corrections_list = corrections.get(c.pk, [])
    entries, loose, loose_exams = _group(items, exams)
    chapters = sorted(entries.values(), key=lambda e: e['chapter'].sort_key)
    crumbs = ([(g.track.name, g.track.get_absolute_url())] if g.track_id else []) + [(g.name, g.get_absolute_url()), (subject.name, None)]
    # Les chapitres sont paginés (20 par page) : une grosse matière ne doit pas peser 100 Ko sur un téléphone.
    page = Paginator(chapters, HUB_PAGE_SIZE).get_page(request.GET.get('page'))
    first = page.number == 1
    ctx = {'grade': g, 'subject': subject, 'chapters': list(page.object_list), 'chapters_page': page,
           'papers': papers if first else [], 'loose': loose if first else [], 'loose_exams': loose_exams if first else [],
           'accessible': services.access_ids(request.user, items), 'crumbs': _crumbs(*crumbs), 'chapter_total': len(chapters)}
    n = len(chapters)
    desc = (f'{subject.name} en {g} : {n} chapitre{"s" if n > 1 else ""}, avec leçons, résumés, TD corrigés, examens QCM et vidéos pour réviser.')[:158]
    crumbs_ld = ([('Apprendre', '/apprendre/')] + ([(g.track.name, g.track.get_absolute_url())] if g.track_id else [])
                 + [(g.name, g.get_absolute_url()), (subject.name, None)])
    listing = {'@context': 'https://schema.org', '@type': 'ItemList', 'name': f'{subject.name} · {g}',
               'itemListElement': [{'@type': 'ListItem', 'position': i, 'name': e['chapter'].label,
                                    'url': request.build_absolute_uri(e['chapter'].get_absolute_url())}
                                   for i, e in enumerate(chapters[:50], 1)]}
    ctx.update(seo(desc, f'{subject.name} en {g} : chapitres, cours, TD et examens — DECEL',
                   structured_data=[breadcrumbs_ld(request, crumbs_ld), listing]))
    return render(request, 'content/browse_hub.html', ctx)


def chapter(request, pk, slug):
    """Un chapitre : la leçon (ou les leçons de plusieurs professeurs), résumés, TD, examens et vidéos, au même endroit."""
    ch = get_object_or_404(Chapter.objects.select_related('subject', 'grade_level', 'grade_level__track'), pk=pk)
    if slug != ch.slug:
        return redirect(ch.get_absolute_url(), permanent=True)
    items = list(_published_contents().filter(Q(chapter=ch) | Q(chapter__isnull=True, course__chapter=ch))
                 .select_related('subject', 'author', 'chapter', 'course', 'grade_level').order_by('title'))
    exams = list(Exam.objects.filter(Q(chapter=ch) | Q(chapter__isnull=True, course__chapter=ch), status=Exam.Status.PUBLISHED)
                 .select_related('subject').order_by('title'))
    corrections = {}
    for c in _published_contents().filter(kind=Content.Kind.CORRECTION, td__in=[i.pk for i in items if i.kind == Content.Kind.TD]):
        corrections.setdefault(c.td_id, []).append(c)
    entries, _loose, _loose_exams = _group(items + [c for cs in corrections.values() for c in cs], exams)
    e = entries.get(ch.pk) or {'chapter': ch, 'lessons': [], 'summaries': [], 'tds': [], 'videos': [], 'exams': []}
    empty = not any(e[k] for k in ('lessons', 'summaries', 'tds', 'videos', 'exams'))
    if empty and not (request.user.is_authenticated and request.user.can_create_courses):
        raise Http404()
    siblings = sorted(Chapter.objects.filter(subject=ch.subject, grade_level=ch.grade_level), key=lambda x: x.sort_key)
    published_ids = set(_published_contents().exclude(chapter=None).values_list('chapter_id', flat=True)) | set(
        Exam.objects.filter(status=Exam.Status.PUBLISHED).exclude(chapter=None).values_list('chapter_id', flat=True))
    siblings = [x for x in siblings if x.pk in published_ids or x.pk == ch.pk]
    idx = next((i for i, x in enumerate(siblings) if x.pk == ch.pk), 0)
    g = ch.grade_level
    hub_url = reverse('content:hub', kwargs={'pk': g.pk, 'slug': g.slug, 'subject_slug': ch.subject.slug}) if g else None
    crumbs = ([(g.track.name, g.track.get_absolute_url())] if g and g.track_id else []) + ([(g.name, g.get_absolute_url())] if g else []) \
        + [(ch.subject.name, hub_url), (ch.label, None)]
    crumbs_ld = [('Apprendre', '/apprendre/')] + crumbs[:-1] + [(ch.label, None)]
    kinds = [k for k, lab in (('lessons', 'leçon'), ('summaries', 'résumé'), ('tds', 'TD'), ('exams', 'examen'), ('videos', 'vidéo')) if e[k]]
    desc = (f'{ch.label} ({ch.subject.name}' + (f', {g}' if g else '') + ') : ' + (', '.join(
        f'{len(e[k])} {lab}{"s" if len(e[k]) > 1 else ""}' for k, lab in (('lessons', 'leçon'), ('summaries', 'résumé'), ('tds', 'TD'), ('exams', 'examen'), ('videos', 'vidéo')) if e[k])
        or 'pas encore de contenu') + '.')[:158]
    missing = []
    if request.user.is_authenticated and request.user.can_create_courses:
        q = f'?chapitre={ch.pk}'
        for key, label, url in (('lessons', 'une leçon', reverse('content:create', args=['course'])),
                                ('summaries', 'un résumé', reverse('content:create', args=['resume'])),
                                ('tds', 'un TD', reverse('content:create', args=['td'])),
                                ('videos', 'une vidéo', reverse('content:create', args=['video']))):
            if not e[key]:
                missing.append({'label': label, 'url': url + q})
    if request.user.is_authenticated and not empty:   # pour le bloc « Reprendre » de l'accueil
        from django.utils import timezone
        from accounts.models import User
        User.objects.filter(pk=request.user.pk).update(last_chapter=ch, last_chapter_at=timezone.now())
    ctx = {'chapter': ch, 'e': e, 'empty': empty, 'missing': missing, 'accessible': services.access_ids(request.user, items), 'crumbs': _crumbs(*crumbs),
           'prev': siblings[idx - 1] if idx > 0 else None, 'next': siblings[idx + 1] if idx + 1 < len(siblings) else None,
           'subject': ch.subject, 'grade': g, 'can_add': request.user.is_authenticated and request.user.can_create_courses}
    ctx.update(seo(desc, f'{ch.label} · {ch.subject.name} — DECEL', noindex=empty,
                   structured_data=breadcrumbs_ld(request, crumbs_ld)))
    return render(request, 'content/browse_chapter.html', ctx)
