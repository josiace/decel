"""Tout mouvement de DC passe par ici, et nulle part ailleurs.

Garanties :
- chaque opération est atomique (tout ou rien) ;
- le portefeuille est verrouillé pendant l'opération (pas de double dépense en parallèle sur PostgreSQL) ;
- le solde ne peut jamais être négatif ;
- une clé d'idempotence évite d'appliquer deux fois la même opération (double clic, rejeu de webhook) ;
- montants entiers uniquement.
"""
from django.db import IntegrityError, transaction

from core import rules

from .models import DCTransaction, Wallet


class WalletError(Exception):
    """Erreur métier sur le portefeuille (message affichable à l'utilisateur)."""


class InsufficientFunds(WalletError):
    pass


class InvalidAmount(WalletError):
    pass


def _check_amount(amount):
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise InvalidAmount('Le montant doit être un nombre entier de DC.')
    if amount <= 0:
        raise InvalidAmount('Le montant doit être supérieur à zéro.')
    if amount > rules.MAX_TRANSACTION_DC:
        raise InvalidAmount(f'Montant trop élevé (maximum {rules.MAX_TRANSACTION_DC} DC).')


def _locked_wallet(user):
    """Portefeuille de l'utilisateur, créé au besoin, verrouillé jusqu'à la fin de la transaction."""
    Wallet.objects.get_or_create(user=user)
    return Wallet.objects.select_for_update().get(user=user)


def get_balance(user):
    wallet = Wallet.objects.filter(user=user).first()
    return wallet.balance if wallet else 0


def _existing(key, wallet, signed_amount, kind):
    """Rejeu d'une opération déjà appliquée : on renvoie la transaction d'origine, sans rien refaire."""
    tx = DCTransaction.objects.filter(idempotency_key=key).first()
    if tx is None:
        return None
    if tx.wallet_id != wallet.pk or tx.amount != signed_amount or tx.kind != kind:
        raise WalletError("Cette clé d'opération est déjà utilisée pour une autre opération.")
    return tx


def _apply(user, signed_amount, kind, description, reference, idempotency_key):
    with transaction.atomic():
        wallet = _locked_wallet(user)
        if idempotency_key:
            tx = _existing(idempotency_key, wallet, signed_amount, kind)
            if tx:
                return tx
        new_balance = wallet.balance + signed_amount
        if new_balance < 0:
            raise InsufficientFunds(f'Solde insuffisant : {wallet.balance} DC disponibles, {-signed_amount} DC nécessaires.')
        wallet.balance = new_balance
        wallet.save(update_fields=['balance', 'updated_at'])
        try:
            with transaction.atomic():
                return DCTransaction.objects.create(
                    wallet=wallet, kind=kind, amount=signed_amount, balance_after=new_balance,
                    description=description[:255], reference=str(reference)[:64],
                    idempotency_key=idempotency_key or None)
        except IntegrityError:
            raise WalletError("Cette opération est déjà en cours de traitement.")


def credit(user, amount, kind, description='', reference='', idempotency_key=None):
    _check_amount(amount)
    return _apply(user, amount, kind, description, reference, idempotency_key)


def debit(user, amount, kind, description='', reference='', idempotency_key=None):
    _check_amount(amount)
    return _apply(user, -amount, kind, description, reference, idempotency_key)


def split_sale(price):
    """Répartition d'une vente en nombres entiers : (part du créateur, part de la plateforme)."""
    creator = price * rules.CREATOR_COMMISSION_PERCENT // 100
    return creator, price - creator


def pay_for_content(buyer, seller, price, reference, description=''):
    """L'acheteur paie ; le créateur reçoit sa part. Tout ou rien, et rejouable sans risque.

    `reference` identifie l'achat (ex. « content:12 ») : un même acheteur ne paie jamais deux fois
    la même référence, même en cas de double clic.
    """
    _check_amount(price)
    if seller is not None and seller.pk == buyer.pk:
        raise WalletError('Tu ne peux pas acheter ton propre contenu.')
    with transaction.atomic():
        debit_tx = debit(buyer, price, DCTransaction.Kind.PURCHASE, description, reference,
                         idempotency_key=f'purchase:{buyer.pk}:{reference}')
        creator_share, _ = split_sale(price)
        if seller is not None and creator_share > 0:
            credit(seller, creator_share, DCTransaction.Kind.SALE, description, reference,
                   idempotency_key=f'sale:{buyer.pk}:{reference}')
        return debit_tx
