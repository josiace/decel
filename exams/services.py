"""Règles des examens : démarrer, répondre (sauvegarde auto), remettre, publier. Les vues ne font que déléguer."""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from . import scoring
from .signals import exam_submitted
from .models import Attempt, AttemptAnswer, Choice, Exam, ExamSettings, Question


class ExamError(Exception):
    """Erreur métier affichable à l'utilisateur."""


def deadline(attempt):
    minutes = attempt.exam.duration_minutes
    return attempt.started_at + timedelta(minutes=minutes) if minutes else None


def is_expired(attempt, now=None):
    d = deadline(attempt)
    return bool(d and (now or timezone.now()) > d)


def start_attempt(user, exam):
    """Démarre ou REPREND la tentative en cours (fermer l'onglet ne fait rien perdre)."""
    if exam.status != Exam.Status.PUBLISHED:
        raise ExamError("Cet examen n'est pas disponible.")
    if not exam.questions.exists():
        raise ExamError("Cet examen n'a pas encore de questions.")
    existing = Attempt.objects.filter(user=user, exam=exam, status=Attempt.Status.IN_PROGRESS).first()
    if existing:
        return existing, False
    try:
        with transaction.atomic():
            return Attempt.objects.create(user=user, exam=exam), True
    except IntegrityError:  # double clic simultané : l'autre requête a gagné
        return Attempt.objects.get(user=user, exam=exam, status=Attempt.Status.IN_PROGRESS), False


def save_answer(attempt, question_id, choice_ids):
    """Sauvegarde automatique d'une réponse. Refuse si la tentative est finie, expirée ou si les données sont fausses."""
    with transaction.atomic():
        attempt = Attempt.objects.select_for_update().select_related('exam').get(pk=attempt.pk)
        if attempt.status != Attempt.Status.IN_PROGRESS:
            raise ExamError('Cette tentative est terminée.')
        if is_expired(attempt):
            raise ExamError('Le temps est écoulé.')
        try:
            question = attempt.exam.questions.get(pk=question_id)
        except (Question.DoesNotExist, ValueError, TypeError):
            raise ExamError('Question inconnue.')
        if not isinstance(choice_ids, (list, tuple)) or any(isinstance(c, bool) or not isinstance(c, int) for c in choice_ids):
            raise ExamError('Réponse invalide.')
        ids = sorted(set(choice_ids))
        valid = set(question.choices.values_list('pk', flat=True))
        if not set(ids) <= valid:
            raise ExamError('Réponse invalide.')
        AttemptAnswer.objects.update_or_create(attempt=attempt, question=question, defaults={'selected': ids})


def submit(attempt):
    """Remet la tentative : calcule et FIGE les notes. Rejouable sans risque."""
    attempt, newly = _submit(attempt)
    if newly:
        # après la transaction ; send_robust : un souci de motivation ne doit jamais gâcher une remise
        exam_submitted.send_robust(sender=Attempt, attempt=attempt)
    return attempt


def _submit(attempt):
    with transaction.atomic():
        attempt = Attempt.objects.select_for_update().select_related('exam').get(pk=attempt.pk)
        if attempt.status == Attempt.Status.SUBMITTED:
            return attempt, False
        global_mode = ExamSettings.load().grading_mode
        saved = {a.question_id: a for a in attempt.answers.all()}
        total = maximum = 0
        for q in attempt.exam.questions.prefetch_related('choices'):
            correct = {c.pk for c in q.choices.all() if c.is_correct}
            if not correct:
                continue  # question mal formée : ignorée plutôt que de fausser la note
            mode = scoring.effective_mode(q.grading_mode, global_mode)
            ans = saved.get(q.pk) or AttemptAnswer(attempt=attempt, question=q, selected=[])
            valid_selected = set(ans.selected) & {c.pk for c in q.choices.all()}
            ans.correct = sorted(correct)
            ans.points = q.points
            ans.mode_used = mode
            ans.score_half = scoring.score_question(valid_selected, correct, q.points, mode)
            ans.is_fully_correct = valid_selected == correct
            ans.save()
            total += ans.score_half
            maximum += q.points * 2
        attempt.score_half, attempt.max_half = total, maximum
        attempt.status = Attempt.Status.SUBMITTED
        attempt.submitted_at = timezone.now()
        attempt.save()
        return attempt, True


def validate_exam(exam):
    """Liste les problèmes empêchant la publication (vide = prêt)."""
    problems = []
    questions = list(exam.questions.prefetch_related('choices'))
    if not questions:
        problems.append("Ajoute au moins une question.")
    for i, q in enumerate(questions, 1):
        choices = list(q.choices.all())
        if len(choices) < 2:
            problems.append(f'Question {i} : au moins 2 propositions.')
        if not any(c.is_correct for c in choices):
            problems.append(f'Question {i} : coche au moins une bonne réponse.')
        if all(c.is_correct for c in choices) and len(choices) >= 2:
            problems.append(f'Question {i} : toutes les propositions sont justes, vérifie.')
    return problems


def publish(exam):
    problems = validate_exam(exam)
    if problems:
        raise ExamError(' '.join(problems[:3]))
    exam.status = Exam.Status.PUBLISHED
    exam.published_at = exam.published_at or timezone.now()
    exam.save(update_fields=['status', 'published_at', 'updated_at'])


def archive(exam):
    exam.status = Exam.Status.ARCHIVED
    exam.save(update_fields=['status', 'updated_at'])


def regrade_exam(exam):
    """Après correction d'une erreur de l'auteur : recalcule les tentatives déjà remises avec les bonnes réponses actuelles.
    Utilise la règle figée de chaque réponse (le changement de mode global n'a aucun effet rétroactif)."""
    count = 0
    with transaction.atomic():
        for attempt in Attempt.objects.select_for_update().filter(exam=exam, status=Attempt.Status.SUBMITTED):
            total = maximum = 0
            for ans in attempt.answers.select_related('question').prefetch_related('question__choices'):
                q = ans.question
                correct = {c.pk for c in q.choices.all() if c.is_correct}
                if not correct:
                    continue
                valid = set(ans.selected) & {c.pk for c in q.choices.all()}
                ans.correct, ans.points = sorted(correct), q.points
                ans.score_half = scoring.score_question(valid, correct, q.points, ans.mode_used or scoring.STRICT)
                ans.is_fully_correct = valid == correct
                ans.save()
                total += ans.score_half
                maximum += q.points * 2
            attempt.score_half, attempt.max_half = total, maximum
            attempt.save(update_fields=['score_half', 'max_half'])
            count += 1
    return count
