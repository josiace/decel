"""« Anciens sujets » : les épreuves des années passées, classées par niveau, matière, année universitaire et session."""
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render

from catalog.models import GradeLevel
from core.seo import breadcrumbs_ld, seo

from .models import Content

PAPER = Content.Kind.PAST_PAPER


def published_papers():
    return Content.objects.filter(status=Content.Status.PUBLISHED, kind=PAPER)


def landing(request):
    counts = {r['grade_level_id']: r['n'] for r in published_papers().exclude(grade_level=None)
              .values('grade_level_id').annotate(n=Count('id'))}
    grades = [g for g in GradeLevel.objects.filter(pk__in=counts, is_active=True).select_related('track')]
    latest = list(published_papers().select_related('subject', 'grade_level', 'grade_level__track')
                  .order_by('-academic_year', '-published_at')[:8])
    ctx = {'rows': [{'grade': g, 'n': counts[g.pk]} for g in grades], 'latest': latest, 'accessible': set()}
    ctx.update(seo("Anciens sujets d'examen de la faculté, classés par niveau, matière, année et session, avec les corrigés. Gratuits, lisibles sur téléphone.",
                   "Anciens sujets d'examen (avec corrigés) — DECEL", noindex=not (grades or latest),
                   structured_data=breadcrumbs_ld(request, [('Anciens sujets', None)])))
    return render(request, 'content/papers_landing.html', ctx)


def grade(request, pk, slug):
    g = get_object_or_404(GradeLevel.objects.select_related('track'), pk=pk, is_active=True)
    if slug != g.slug:
        return redirect('content:papers_grade', pk=g.pk, slug=g.slug, permanent=True)
    papers = list(published_papers().filter(grade_level=g).select_related('subject').order_by('subject__name', '-academic_year', 'session', 'title'))
    corrections = {}
    for c in Content.objects.filter(status=Content.Status.PUBLISHED, kind=Content.Kind.CORRECTION, td__in=[p.pk for p in papers]):
        corrections.setdefault(c.td_id, []).append(c)
    subjects = []
    for p in papers:
        p.corrections_list = corrections.get(p.pk, [])
        if not subjects or subjects[-1]['subject'].pk != p.subject_id:
            subjects.append({'subject': p.subject, 'papers': []})
        subjects[-1]['papers'].append(p)
    names = ', '.join(s['subject'].name for s in subjects[:6])
    ctx = {'grade': g, 'subjects': subjects, 'n': len(papers)}
    ctx.update(seo((f"Anciens sujets d'examen de {g}" + (f' : {names}.' if names else '.'))[:158],
                   f"Anciens sujets {g} : examens corrigés par matière — DECEL", noindex=not papers,
                   structured_data=breadcrumbs_ld(request, [('Anciens sujets', '/anciens-sujets/'), (g.name, None)])))
    return render(request, 'content/papers_grade.html', ctx)
