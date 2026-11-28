"""Calculs des analyses (aucune écriture). Tous les pourcentages sont des entiers arrondis au plus proche.

Respect de la vie privée : la comparaison avec les autres n'est donnée que si au moins MIN_COHORT personnes
ont passé l'examen, et ne montre jamais de noms.
"""
from django.db.models import Avg, Count, ExpressionWrapper, F, FloatField, IntegerField, Max, Q, Sum

from content.models import Completion, Content, Purchase, Review
from engagement import services as engagement
from engagement.models import ProgressStats
from exams.models import Attempt, AttemptAnswer, Exam
from wallet.services import split_sale

MIN_COHORT = 5
MIN_CHAPTER_ANSWERS = 3
WEAK_BELOW = 70
TREND_LIMIT = 60
MAX_COHORT_EXAMS = 30


def pct(got, total):
    return (got * 100 + total // 2) // total if total else 0


def _attempts(user):
    return Attempt.objects.filter(user=user, status=Attempt.Status.SUBMITTED, max_half__gt=0)


def summary(user):
    agg = _attempts(user).aggregate(got=Sum('score_half'), total=Sum('max_half'), n=Count('id'))
    stats = ProgressStats.objects.filter(user=user).first()
    xp = stats.xp if stats else 0
    return {'attempts': agg['n'] or 0, 'average': pct(agg['got'] or 0, agg['total'] or 0),
            'completions': Completion.objects.filter(user=user).count(), 'xp': xp, 'level': engagement.level_for(xp),
            'streak': engagement.effective_streak(stats) if stats else 0}


def subject_averages(user):
    rows = (_attempts(user).values('exam__subject', 'exam__subject__name')
            .annotate(got=Sum('score_half'), total=Sum('max_half'), n=Count('id')).order_by())
    out = [{'subject': r['exam__subject__name'], 'pct': pct(r['got'], r['total']), 'attempts': r['n'],
            'weak': pct(r['got'], r['total']) < WEAK_BELOW} for r in rows]
    return sorted(out, key=lambda r: (r['pct'], r['subject']))


def trend(user):
    """Dernières tentatives, de la plus ancienne à la plus récente, pour la courbe d'évolution."""
    last = list(_attempts(user).select_related('exam__subject').order_by('-submitted_at', '-pk')[:TREND_LIMIT])
    return [{'date': a.submitted_at.date().isoformat(), 'pct': a.percent, 'subject': a.exam.subject.name, 'exam': a.exam.title}
            for a in reversed(last)]


def chapter_stats(user, limit=12):
    rows = (AttemptAnswer.objects.filter(attempt__user=user, attempt__status=Attempt.Status.SUBMITTED, question__chapter__isnull=False)
            .values('question__chapter', 'question__chapter__name', 'question__chapter__subject__name')
            .annotate(n=Count('id'), ok=Count('id', filter=Q(is_fully_correct=True))).order_by())
    out = [{'chapter': r['question__chapter__name'], 'subject': r['question__chapter__subject__name'],
            'pct': pct(r['ok'], r['n']), 'answers': r['n'], 'reliable': r['n'] >= MIN_CHAPTER_ANSWERS} for r in rows]
    out.sort(key=lambda r: (not r['reliable'], r['pct'], -r['answers'], r['chapter']))
    return out[:limit]


def cohort_position(user):
    """Pour chaque examen passé : à quel pourcentage des autres participants tu es supérieur (meilleure tentative de chacun)."""
    exam_ids = list(_attempts(user).order_by('-submitted_at').values_list('exam_id', flat=True).distinct()[:MAX_COHORT_EXAMS * 3])
    seen, per_exam = set(), []
    for eid in exam_ids:
        if eid in seen or len(seen) >= MAX_COHORT_EXAMS:
            continue
        seen.add(eid)
        exam = Exam.objects.select_related('subject').get(pk=eid)
        best = (Attempt.objects.filter(exam_id=eid, status=Attempt.Status.SUBMITTED, max_half__gt=0).exclude(user=exam.author_id)
                .values('user').annotate(best=Max(F('score_half') * 1.0 / F('max_half'), output_field=FloatField())).order_by())
        total = best.count()
        mine = next((r['best'] for r in best.filter(user=user)), None)
        if mine is None or total < MIN_COHORT:
            per_exam.append({'exam': exam.title, 'subject': exam.subject.name, 'enough': False, 'participants': total})
            continue
        beaten = best.filter(best__lt=mine).count()
        per_exam.append({'exam': exam.title, 'subject': exam.subject.name, 'enough': True, 'participants': total,
                         'better_than': beaten * 100 // (total - 1)})
    valid = [e['better_than'] for e in per_exam if e['enough']]
    return {'exams': per_exam[:10], 'average': round(sum(valid) / len(valid)) if valid else None}


def student_data(user):
    return {'summary': summary(user), 'subjects': subject_averages(user), 'trend': trend(user),
            'chapters': chapter_stats(user), 'cohort': cohort_position(user)}


def chart_payload(data):
    """Ce que le navigateur reçoit pour dessiner les graphiques (jamais envoyé à un non-abonné)."""
    return {'trend': data['trend'], 'subjects': data['subjects'], 'chapters': data['chapters'],
            'weakBelow': WEAK_BELOW}


# ------------------------------------------------------------------ contributeur
def contributor_data(user):
    exams = []
    for exam in Exam.objects.filter(author=user).select_related('subject').order_by('-created_at'):
        att = (Attempt.objects.filter(exam=exam, status=Attempt.Status.SUBMITTED, max_half__gt=0).exclude(user=user))
        agg = att.aggregate(got=Sum('score_half'), total=Sum('max_half'), n=Count('id'), people=Count('user', distinct=True))
        passed = att.annotate(lhs=ExpressionWrapper(F('score_half') * 100, output_field=IntegerField())).filter(
            lhs__gte=exam.passing_percent * F('max_half')).count() if agg['n'] else 0
        qrows = (AttemptAnswer.objects.filter(question__exam=exam, attempt__status=Attempt.Status.SUBMITTED).exclude(attempt__user=user)
                 .values('question', 'question__text').annotate(n=Count('id'), ok=Count('id', filter=Q(is_fully_correct=True))).order_by())
        hardest = sorted(({'text': r['question__text'][:90], 'pct': pct(r['ok'], r['n']), 'answers': r['n']}
                          for r in qrows if r['n'] >= MIN_CHAPTER_ANSWERS), key=lambda r: (r['pct'], -r['answers']))[:3]
        exams.append({'id': exam.pk, 'title': exam.title, 'status': exam.get_status_display(), 'subject': exam.subject.name,
                      'participants': agg['people'] or 0, 'attempts': agg['n'] or 0, 'average': pct(agg['got'] or 0, agg['total'] or 0),
                      'pass_rate': pct(passed, agg['n'] or 0), 'hardest': hardest})
    contents, earned = [], 0
    for c in Content.objects.filter(author=user).select_related('subject').order_by('-created_at'):
        prices = list(Purchase.objects.filter(content=c).values_list('price_paid', flat=True))
        revenue = sum(split_sale(p)[0] for p in prices)
        earned += revenue
        rating = Review.objects.filter(content=c).aggregate(avg=Avg('rating'), n=Count('id'))
        contents.append({'id': c.pk, 'title': c.title, 'kind': c.get_kind_display(), 'status': c.get_status_display(),
                         'sales': len(prices), 'revenue': revenue, 'completions': Completion.objects.filter(content=c).count(),
                         'rating': round(rating['avg'], 1) if rating['avg'] else None, 'ratings': rating['n']})
    return {'exams': exams, 'contents': contents, 'earned': earned,
            'sales': sum(c['sales'] for c in contents), 'participants': sum(e['participants'] for e in exams)}
