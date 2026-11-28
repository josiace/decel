"""XP, niveaux, séries, badges, récompenses d'examen, classement, recommandations.

Règles chiffrées : core/rules.py. Tout ce qui rapporte de l'XP ou des DC passe ici, avec une clé unique :
rejouer un signal ou cliquer deux fois ne donne jamais deux fois.
"""
from datetime import timedelta
from math import isqrt

from django.db import transaction
from django.db.models import Count, ExpressionWrapper, F, IntegerField, Sum
from django.utils import timezone

from core import rules
from wallet import services as wallet
from wallet.models import DCTransaction

from .badges import BADGES
from .models import ExamReward, ProgressStats, UserBadge, XPEvent


# ------------------------------------------------------------------ niveaux
def level_for(xp):
    return isqrt(xp // rules.XP_LEVEL_BASE) + 1


def xp_for_level(level):
    return rules.XP_LEVEL_BASE * (level - 1) ** 2


def level_progress(xp):
    """(niveau, XP dans le niveau, XP nécessaire pour le suivant, pourcentage entier)."""
    lvl = level_for(xp)
    low, high = xp_for_level(lvl), xp_for_level(lvl + 1)
    return lvl, xp - low, high - low, ((xp - low) * 100) // (high - low)


def _locked_stats(user):
    ProgressStats.objects.get_or_create(user=user)
    return ProgressStats.objects.select_for_update().get(user=user)


def effective_streak(stats, today=None):
    """Une série non prolongée depuis plus d'un jour est cassée, même si la base ne l'a pas encore remise à zéro."""
    today = today or timezone.localdate()
    if stats.last_active and stats.last_active >= today - timedelta(days=1):
        return stats.streak_current
    return 0


# ------------------------------------------------------------------ XP et série
def _touch_streak(stats, today):
    if stats.last_active == today:
        return
    if stats.last_active == today - timedelta(days=1):
        stats.streak_current += 1
    else:
        stats.streak_current = 1
    stats.streak_best = max(stats.streak_best, stats.streak_current)
    stats.last_active = today


def record_activity(user):
    """Compte la journée dans la série (sans XP)."""
    with transaction.atomic():
        stats = _locked_stats(user)
        _touch_streak(stats, timezone.localdate())
        stats.save(update_fields=['streak_current', 'streak_best', 'last_active'])
    check_badges(user)


def award_xp(user, amount, reason, key, label=''):
    """Donne de l'XP UNE fois par `key`. Retourne True si c'est nouveau. Compte aussi la journée dans la série."""
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        return False
    with transaction.atomic():
        stats = _locked_stats(user)
        _touch_streak(stats, timezone.localdate())
        _, created = XPEvent.objects.get_or_create(key=key, defaults={'user': user, 'amount': amount, 'reason': reason, 'label': label[:200]})
        if created:
            stats.xp += amount
        stats.save(update_fields=['xp', 'streak_current', 'streak_best', 'last_active'])
    check_badges(user)
    return created


# ------------------------------------------------------------------ badges
def stats_for_badges(user):
    from content.models import Completion
    from exams.models import Attempt
    submitted = Attempt.objects.filter(user=user, status=Attempt.Status.SUBMITTED, max_half__gt=0)
    passed = submitted.annotate(
        lhs=ExpressionWrapper(F('score_half') * 100, output_field=IntegerField()),
        rhs=ExpressionWrapper(F('exam__passing_percent') * F('max_half'), output_field=IntegerField()),
    ).filter(lhs__gte=F('rhs')).count()
    progress = ProgressStats.objects.filter(user=user).first()
    xp = progress.xp if progress else 0
    return {'completions': Completion.objects.filter(user=user).count(), 'attempts': submitted.count(), 'passed': passed,
            'perfect': submitted.filter(score_half=F('max_half')).count(),
            'streak_best': progress.streak_best if progress else 0, 'level': level_for(xp)}


def check_badges(user):
    """Attribue les badges mérités. Retourne la liste des codes nouvellement obtenus."""
    s = stats_for_badges(user)
    have = set(UserBadge.objects.filter(user=user).values_list('code', flat=True))
    new = []
    for code, _name, _desc, _icon, cond in BADGES:
        if code not in have and cond(s):
            _, created = UserBadge.objects.get_or_create(user=user, code=code)
            if created:
                new.append(code)
    return new


# ------------------------------------------------------------------ événements
def on_content_completed(user, content):
    reasons = {'course': (rules.XP_COURSE_READ, 'cours'), 'td': (rules.XP_TD_COMPLETED, 'td'),
               'correction': (rules.XP_CORRECTION_READ, 'corrige'),
               'summary': (rules.XP_COURSE_READ, 'cours')}
    amount, reason = reasons.get(content.kind, (rules.XP_COURSE_READ, 'cours'))
    award_xp(user, amount, reason, key=f'completion:{user.pk}:{content.pk}', label=content.title)


def _score_bp(attempt):
    return (attempt.score_half * 10000) // attempt.max_half if attempt.max_half else 0


def on_exam_submitted(attempt):
    """XP à la 1re tentative qualifiante, DC selon les règles anti-abus. Aucun gain sur son propre examen."""
    exam, user = attempt.exam, attempt.user
    if user.pk == exam.author_id or attempt.max_half == 0:
        return
    answered = [a for a in attempt.answers.all() if a.selected]
    if not answered:
        return  # remettre une copie blanche ne rapporte rien
    # défi du jour : un examen dans la journée, une seule fois par jour
    award_xp(user, rules.XP_DAILY_CHALLENGE, 'defi', key=f'daily:{user.pk}:{timezone.localdate()}', label='Défi du jour')
    correct = sum(1 for a in attempt.answers.all() if a.is_fully_correct)
    if correct:
        award_xp(user, correct * rules.XP_PER_CORRECT_ANSWER, 'examen', key=f'exam:{user.pk}:{exam.pk}', label=exam.title)
    else:
        record_activity(user)
    reward_exam(attempt)


def reward_exam(attempt):
    """DC : examen d'au moins 5 questions, note >= 50 %, puis seulement si on progresse de >= 10 points,
    3 fois maximum par examen, et au plus 20 DC par jour. Retourne le montant versé (0 si rien)."""
    exam, user = attempt.exam, attempt.user
    if exam.questions.count() < rules.EXAM_REWARD_MIN_QUESTIONS:
        return 0
    bp = _score_bp(attempt)
    with transaction.atomic():
        _locked_stats(user)  # verrou : deux remises simultanées ne peuvent pas dépasser le plafond du jour
        if ExamReward.objects.filter(attempt=attempt).exists():
            return 0
        previous = list(ExamReward.objects.filter(user=user, exam=exam).values_list('score_bp', flat=True))
        if previous:
            if len(previous) >= rules.EXAM_REWARD_MAX_PER_EXAM:
                return 0
            if bp < max(previous) + rules.EXAM_REWARD_MIN_IMPROVEMENT * 100:
                return 0
        elif bp < rules.EXAM_REWARD_MIN_SCORE * 100:
            return 0
        today = timezone.localdate()
        earned_today = ExamReward.objects.filter(user=user, created_at__date=today).aggregate(t=Sum('amount'))['t'] or 0
        if earned_today + rules.EXAM_REWARD_DC > rules.EXAM_REWARD_DAILY_CAP_DC:
            return 0
        wallet.credit(user, rules.EXAM_REWARD_DC, DCTransaction.Kind.REWARD, description=f'Examen : {exam.title}'[:255],
                      reference=f'exam:{exam.pk}', idempotency_key=f'exam-reward:{attempt.pk}')
        ExamReward.objects.create(user=user, exam=exam, attempt=attempt, amount=rules.EXAM_REWARD_DC, score_bp=bp)
    return rules.EXAM_REWARD_DC


# ------------------------------------------------------------------ classement
def display_name(user):
    first = (user.first_name or '').strip() or 'Étudiant'
    last = (user.last_name or '').strip()
    return f'{first} {last[0].upper()}.' if last else first


def leaderboard(period='week', limit=None, me=None):
    """Classement par XP : (lignes [(rang, nom, xp, est_moi)], (rang, xp) de `me` ou None).
    Seuls les élèves qui acceptent d'y apparaître sont comptés. Égalité = même rang."""
    limit = limit or rules.LEADERBOARD_SIZE
    if period == 'week':
        since = timezone.now() - timedelta(days=7)
        rows = (XPEvent.objects.filter(created_at__gte=since, user__progress__show_in_leaderboard=True)
                .values('user').annotate(total=Sum('amount')).order_by('-total', 'user_id'))
    else:
        rows = (ProgressStats.objects.filter(show_in_leaderboard=True, xp__gt=0)
                .annotate(total=F('xp')).values('user', 'total').order_by('-total', 'user_id'))
    from accounts.models import User
    top = list(rows[:limit])
    users = User.objects.in_bulk([r['user'] for r in top])
    lines, rank, previous = [], 0, None
    for i, r in enumerate(top, 1):
        if r['total'] != previous:
            rank, previous = i, r['total']
        lines.append((rank, display_name(users[r['user']]), r['total'], me is not None and r['user'] == me.pk))
    mine = None
    if me is not None:
        stats = ProgressStats.objects.filter(user=me, show_in_leaderboard=True).first()
        if stats:
            total = (XPEvent.objects.filter(user=me, created_at__gte=since).aggregate(t=Sum('amount'))['t'] or 0
                     if period == 'week' else stats.xp)
            if total:
                mine = (rows.filter(total__gt=total).count() + 1, total)
    return lines, mine


# ------------------------------------------------------------------ recommandations
def recommend(user, limit=3):
    """Règles simples et lisibles : on pousse les matières où la moyenne est la plus basse."""
    from content.models import Completion, Content
    from content.services import access_ids
    from exams.models import Attempt, Exam
    weak = list(Attempt.objects.filter(user=user, status=Attempt.Status.SUBMITTED, max_half__gt=0)
                .values('exam__subject', 'exam__subject__name')
                .annotate(got=Sum('score_half'), total=Sum('max_half'), n=Count('id'))
                .order_by())
    for w in weak:
        w['pct'] = (w['got'] * 100) // w['total']
    weak.sort(key=lambda w: (w['pct'], w['exam__subject']))
    weak = [w for w in weak if w['pct'] < 80][:2]
    done_exams = set(Attempt.objects.filter(user=user, status=Attempt.Status.SUBMITTED).values_list('exam_id', flat=True))
    done_content = set(Completion.objects.filter(user=user).values_list('content_id', flat=True))
    exams_qs = Exam.objects.filter(status=Exam.Status.PUBLISHED).exclude(author=user).select_related('subject')
    content_qs = (Content.objects.filter(status=Content.Status.PUBLISHED).exclude(author=user).exclude(kind='correction')
                  .select_related('subject'))
    if weak:
        ids = [w['exam__subject'] for w in weak]
        names = ' et '.join(w['exam__subject__name'] for w in weak)
        reason = f'Tes notes sont plus basses en {names} : voici de quoi réviser.'
        exams_qs, content_qs = exams_qs.filter(subject_id__in=ids), content_qs.filter(subject_id__in=ids)
    else:
        reason = 'Pour bien démarrer, voici les contenus les plus récents.'
    exams = [e for e in exams_qs.order_by('-published_at', '-pk')[:30] if e.pk not in done_exams or weak][:limit]
    # en cas de retard dans une matière, on propose d'abord les examens pas encore passés
    exams.sort(key=lambda e: e.pk in done_exams)
    contents = [c for c in content_qs.order_by('-published_at', '-pk')[:30] if c.pk not in done_content][:limit]
    contents = [c for c in contents]
    return {'reason': reason, 'exams': exams[:limit], 'contents': contents[:limit],
            'accessible': access_ids(user, contents) if contents else set()}


# ------------------------------------------------------------------ à réviser (par chapitre)
WEAK_BELOW = 60                    # sous ce pourcentage, le chapitre est à retravailler
REVIEW_AFTER_DAYS = (3, 7, 14)     # répétition espacée : 1re revue après 3 j, puis 7 j, puis 14 j


def chapters_to_review(user, limit=3, now=None):
    """Chapitres à réviser, par chapitre d'examen : d'abord les plus faibles, puis ceux à revoir (répétition espacée).

    `weak`   : le dernier score du chapitre est sous 60 %. On propose de refaire l'examen.
    `review` : le dernier score est bon mais le délai de revue est passé (3, 7 puis 14 jours selon le nombre de passages).
    """
    from exams.models import Attempt, Exam
    now = now or timezone.now()
    rows = (Attempt.objects.filter(user=user, status=Attempt.Status.SUBMITTED, max_half__gt=0, exam__chapter__isnull=False,
                                   submitted_at__isnull=False)
            .select_related('exam', 'exam__chapter', 'exam__chapter__subject', 'exam__chapter__grade_level')
            .order_by('submitted_at'))
    per = {}
    for a in rows:
        d = per.setdefault(a.exam.chapter_id, {'chapter': a.exam.chapter, 'n': 0})
        d['n'] += 1
        d['pct'] = a.score_half * 100 // a.max_half     # le dernier passage compte
        d['last'] = a.submitted_at
        d['exam'] = a.exam
    weak, due = [], []
    for d in per.values():
        if d['pct'] < WEAK_BELOW:
            d['kind'] = 'weak'
            weak.append(d)
        else:
            wait = REVIEW_AFTER_DAYS[min(d['n'], len(REVIEW_AFTER_DAYS)) - 1]
            if now - d['last'] >= timedelta(days=wait):
                d['kind'] = 'review'
                d['days'] = (now - d['last']).days
                due.append(d)
    weak.sort(key=lambda d: (d['pct'], d['last']))
    due.sort(key=lambda d: d['last'])
    out = (weak + due)[:limit]
    for d in out:
        ch = d['chapter']
        d['where'] = ' › '.join(x for x in (ch.subject.name, ch.grade_level.name if ch.grade_level else '') if x)
        # un examen publié du chapitre à (re)passer ; à défaut, celui du dernier passage
        d['exam'] = (Exam.objects.filter(chapter=ch, status=Exam.Status.PUBLISHED).order_by('-published_at').first() or d['exam'])
    return out


# ------------------------------------------------------------------ défi du jour et objectif de la semaine
def daily_challenge(user):
    today = timezone.localdate()
    return {'done': XPEvent.objects.filter(key=f'daily:{user.pk}:{today}').exists(), 'xp': rules.XP_DAILY_CHALLENGE}


def weekly_goal(user):
    from exams.models import Attempt
    today = timezone.localdate()
    monday = today - timedelta(days=today.weekday())
    n = Attempt.objects.filter(user=user, status=Attempt.Status.SUBMITTED, submitted_at__date__gte=monday).count()
    goal = rules.WEEKLY_GOAL_EXAMS
    return {'n': min(n, goal), 'goal': goal, 'pct': min(n, goal) * 100 // goal, 'done': n >= goal}
