from django.conf import settings
from django.db import models
from django.db.models import Q


class ProgressStats(models.Model):
    """Total d'XP et série d'un élève. Mis à jour uniquement par engagement.services."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='progress')
    xp = models.PositiveBigIntegerField(default=0)
    streak_current = models.PositiveIntegerField(default=0)
    streak_best = models.PositiveIntegerField(default=0)
    last_active = models.DateField(null=True, blank=True)
    show_in_leaderboard = models.BooleanField('Apparaître dans le classement', default=True)

    class Meta:
        verbose_name = 'Progression'
        verbose_name_plural = 'Progressions'

    def __str__(self):
        return f'{self.user_id} : {self.xp} XP'


class XPEvent(models.Model):
    """Journal d'XP : on n'efface ni ne modifie. `key` empêche de gagner deux fois pour la même chose."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='xp_events')
    amount = models.PositiveIntegerField()
    reason = models.CharField(max_length=24)
    label = models.CharField(max_length=200, blank=True)
    key = models.CharField(max_length=120, unique=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [models.CheckConstraint(check=Q(amount__gt=0), name='xp_amount_positive')]


class UserBadge(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='badges')
    code = models.CharField(max_length=30)
    awarded_at = models.DateTimeField(auto_now_add=True)
    seen = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'code'], name='one_badge_per_user_code')]


class ExamReward(models.Model):
    """Récompense en DC pour un examen. Une ligne par tentative récompensée (OneToOne : jamais deux fois)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='exam_rewards')
    exam = models.ForeignKey('exams.Exam', on_delete=models.CASCADE, related_name='rewards')
    attempt = models.OneToOneField('exams.Attempt', on_delete=models.CASCADE, related_name='reward')
    amount = models.PositiveIntegerField()
    score_bp = models.PositiveIntegerField(help_text='Note en centièmes de % (7500 = 75 %)')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
