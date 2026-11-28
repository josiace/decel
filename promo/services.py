import re
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from billing.models import SubscriptionPeriod
from wallet import services as wallet
from wallet.models import DCTransaction

from .models import PromoCode, PromoFailure, Redemption

MAX_FAILURES = 5                     # essais ratés autorisés...
FAILURE_WINDOW = timedelta(hours=1)  # ...par heure et par personne

GENERIC = "Ce code n'est pas valide."  # même message pour inconnu/expiré/épuisé : on ne révèle rien


class PromoError(Exception):
    """Erreur affichable à l'utilisateur."""


def clean_code(value):
    return re.sub(r'\s+', '', value or '').upper()


def redeem(user, raw_code):
    code = clean_code(raw_code)
    since = timezone.now() - FAILURE_WINDOW
    if PromoFailure.objects.filter(user=user, created_at__gte=since).count() >= MAX_FAILURES:
        raise PromoError('Trop d’essais ratés. Réessaie dans une heure.')
    problem = red = None
    with transaction.atomic():
        promo = PromoCode.objects.select_for_update().filter(code=code).first()  # verrou : le plafond d'utilisations tient même en parallèle
        now = timezone.now()
        if not promo or not promo.is_active or (promo.expires_at and promo.expires_at <= now):
            problem = GENERIC
        elif Redemption.objects.filter(code=promo, user=user).exists():
            problem = 'Tu as déjà utilisé ce code.'
        elif promo.redemptions.count() >= promo.max_uses:
            problem = GENERIC
        else:
            red = Redemption.objects.create(code=promo, user=user, kind=promo.kind, value=promo.value)
            if promo.kind == PromoCode.Kind.DC:
                wallet.credit(user, promo.value, DCTransaction.Kind.BONUS, f'Code promo {promo.code}',
                              reference=f'promo:{red.pk}', idempotency_key=f'promo:{promo.pk}:{user.pk}')
            else:
                current_end = (SubscriptionPeriod.objects.filter(user=user, ends_at__gt=now).order_by('-ends_at')
                               .values_list('ends_at', flat=True).first())
                start = current_end or now
                SubscriptionPeriod.objects.create(user=user, plan_name=f'Code {promo.code}', starts_at=start,
                                                  ends_at=start + timedelta(days=promo.value))
    if problem:
        if problem == GENERIC:
            PromoFailure.objects.create(user=user)  # enregistré après la transaction, donc conservé
        raise PromoError(problem)
    return red
