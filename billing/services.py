"""Paiements : demande par l'élève, validation par l'équipe, crédit des DC ou activation de l'abonnement.

Rien n'est crédité automatiquement : une demande reste « en attente » jusqu'à vérification humaine.
Chaque validation est atomique et ne s'applique qu'une fois (verrou + clé d'idempotence du portefeuille).
"""
import re
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from wallet import services as wallet
from wallet.models import DCTransaction

from .models import DCPack, PaymentRequest, Plan, SubscriptionPeriod

MAX_PENDING_PER_USER = 3


class BillingError(Exception):
    """Erreur métier affichable à l'utilisateur."""


def clean_reference(value):
    ref = re.sub(r'\s+', '', value or '').upper()
    if not 6 <= len(ref) <= 40 or not re.fullmatch(r'[A-Z0-9._\-/]+', ref):
        raise BillingError("La référence doit contenir 6 à 40 caractères (lettres, chiffres, tirets), comme dans le SMS reçu.")
    return ref


def request_payment(user, kind, item_id, method, reference):
    if method not in PaymentRequest.Method.values:
        raise BillingError('Moyen de paiement inconnu.')
    ref = clean_reference(reference)
    if PaymentRequest.objects.filter(user=user, status=PaymentRequest.Status.PENDING).count() >= MAX_PENDING_PER_USER:
        raise BillingError(f"Tu as déjà {MAX_PENDING_PER_USER} demandes en attente : patiente le temps de leur vérification.")
    if kind == PaymentRequest.Kind.RECHARGE:
        item = DCPack.objects.filter(pk=item_id, is_active=True).first()
        data = dict(pack=item, label=item.name if item else '', amount_fcfa=item.price_fcfa if item else 0, dc=item.dc if item else 0, days=0)
    elif kind == PaymentRequest.Kind.SUBSCRIPTION:
        item = Plan.objects.filter(pk=item_id, is_active=True).first()
        data = dict(plan=item, label=item.name if item else '', amount_fcfa=item.price_fcfa if item else 0, dc=0, days=item.days if item else 0)
    else:
        raise BillingError('Type de demande inconnu.')
    if item is None:
        raise BillingError("Cette offre n'est plus disponible.")
    try:
        with transaction.atomic():
            return PaymentRequest.objects.create(user=user, kind=kind, method=method, reference=ref, **data)
    except IntegrityError:
        raise BillingError("Cette référence de transaction a déjà été utilisée. Vérifie le SMS, ou contacte-nous si c'est une erreur.")


def _notify(user, text, url):
    from inbox.services import notify
    notify(user, text, url)


def approve(payment, reviewer):
    """Valide : crédite les DC ou prolonge l'abonnement. Sans effet si déjà traitée."""
    with transaction.atomic():
        p = PaymentRequest.objects.select_for_update().select_related('user').get(pk=payment.pk)
        if p.status != PaymentRequest.Status.PENDING:
            raise BillingError('Cette demande a déjà été traitée.')
        if p.kind == PaymentRequest.Kind.RECHARGE:
            wallet.credit(p.user, p.dc, DCTransaction.Kind.RECHARGE, description=f'Recharge : {p.label}'[:255],
                          reference=f'payment:{p.pk}', idempotency_key=f'payment:{p.pk}')
        else:
            now = timezone.now()
            current_end = (SubscriptionPeriod.objects.filter(user=p.user, ends_at__gt=now).order_by('-ends_at')
                           .values_list('ends_at', flat=True).first())
            start = current_end or now  # un renouvellement s'ajoute à la fin de la période en cours
            SubscriptionPeriod.objects.create(user=p.user, plan_name=p.label, starts_at=start,
                                              ends_at=start + timedelta(days=p.days), payment=p)
        p.status = PaymentRequest.Status.APPROVED
        p.reviewed_by, p.reviewed_at = reviewer, timezone.now()
        p.save(update_fields=['status', 'reviewed_by', 'reviewed_at'])
    _notify(p.user, 'Ton paiement est validé : ' + p.label, '/portefeuille/')
    return p


def reject(payment, reviewer, note):
    note = (note or '').strip()
    if not note:
        raise BillingError('Indique la raison du refus : elle sera montrée à l\'élève.')
    with transaction.atomic():
        p = PaymentRequest.objects.select_for_update().get(pk=payment.pk)
        if p.status != PaymentRequest.Status.PENDING:
            raise BillingError('Cette demande a déjà été traitée.')
        p.status, p.admin_note = PaymentRequest.Status.REJECTED, note[:200]
        p.reviewed_by, p.reviewed_at = reviewer, timezone.now()
        p.save(update_fields=['status', 'admin_note', 'reviewed_by', 'reviewed_at'])
    _notify(p.user, 'Ton paiement n\'a pas été validé : ' + note, '/mes-paiements/')
    return p


def subscription_end(user):
    """Date de fin de l'abonnement (renouvellements déjà payés compris), ou None s'il n'est pas actif maintenant."""
    now = timezone.now()
    live = SubscriptionPeriod.objects.filter(user=user, ends_at__gt=now)
    if not live.filter(starts_at__lte=now).exists():
        return None
    return live.order_by('-ends_at').values_list('ends_at', flat=True).first()


def is_subscriber(user):
    """Vrai pour un abonné actif et pour l'équipe. C'est ce test qui ouvre les graphiques et analyses."""
    if not getattr(user, 'is_authenticated', False):
        return False
    return bool(user.is_staff or subscription_end(user))
