"""Parrainage : code personnel, filleuls, primes.

La prime n'est versée QUE lorsque le filleul passe son premier vrai examen (au moins 5 questions, copie non blanche).
Créer un compte ne rapporte rien : impossible de gagner des DC avec de faux comptes sans les faire travailler.
Filleul : 25 DC. Parrain : 50 DC, pour 20 filleuls au maximum. Montants et plafond : core/rules.py.
"""
import secrets

from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import User
from core import rules
from wallet import services as wallet
from wallet.models import DCTransaction

ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'   # sans 0/O, 1/I/L : facile à dicter


def ensure_code(user):
    if user.referral_code:
        return user.referral_code
    for _ in range(20):
        code = ''.join(secrets.choice(ALPHABET) for _ in range(7))
        try:
            with transaction.atomic():
                if User.objects.filter(referral_code=code).exists():
                    continue
                User.objects.filter(pk=user.pk, referral_code__isnull=True).update(referral_code=code)
        except IntegrityError:
            continue
        user.refresh_from_db(fields=['referral_code'])
        if user.referral_code:
            return user.referral_code
    raise RuntimeError('Impossible de créer un code de parrainage.')


def find_inviter(raw_code):
    code = (raw_code or '').strip().upper()
    if not code or len(code) > 10:
        return None
    return User.objects.filter(referral_code=code, is_active=True).first()


def summary(user):
    invited = User.objects.filter(referred_by=user)
    rewarded = invited.filter(referral_paid_at__isnull=False).count()
    paid = min(rewarded, rules.REFERRAL_MAX_REWARDED)
    return {'invited': invited.count(), 'rewarded': rewarded, 'earned': paid * rules.REFERRAL_REWARD_DC,
            'max': rules.REFERRAL_MAX_REWARDED, 'reward': rules.REFERRAL_REWARD_DC, 'friend_reward': rules.REFERRED_REWARD_DC}


def pay_if_due(attempt):
    """Appelée à chaque remise d'examen. Retourne True si la prime vient d'être versée."""
    user, exam = attempt.user, attempt.exam
    if not user.referred_by_id or user.referral_paid_at:
        return False
    if user.pk == exam.author_id or attempt.max_half == 0 or exam.questions.count() < rules.EXAM_REWARD_MIN_QUESTIONS:
        return False
    if not any(a.selected for a in attempt.answers.all()):
        return False
    with transaction.atomic():
        u = User.objects.select_for_update().select_related('referred_by').get(pk=user.pk)
        if u.referral_paid_at or not u.referred_by or not u.referred_by.is_active:
            return False
        inviter = u.referred_by
        already = User.objects.filter(referred_by=inviter, referral_paid_at__isnull=False).count()
        wallet.credit(u, rules.REFERRED_REWARD_DC, DCTransaction.Kind.REFERRAL,
                      description='Bienvenue : prime de parrainage', reference=f'referral:{u.pk}',
                      idempotency_key=f'referral:{u.pk}:filleul')
        if already < rules.REFERRAL_MAX_REWARDED:
            wallet.credit(inviter, rules.REFERRAL_REWARD_DC, DCTransaction.Kind.REFERRAL,
                          description=f'Parrainage : {u.first_name} a passé son premier examen'[:255], reference=f'referral:{u.pk}',
                          idempotency_key=f'referral:{u.pk}:parrain')
        u.referral_paid_at = timezone.now()
        u.save(update_fields=['referral_paid_at'])
    return True
