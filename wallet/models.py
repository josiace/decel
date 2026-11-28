from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Wallet(models.Model):
    """Solde en DC d'un utilisateur. Ne se modifie QUE via wallet.services (jamais à la main)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='wallet')
    balance = models.PositiveBigIntegerField('Solde (DC)', default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Portefeuille"
        verbose_name_plural = "Portefeuilles"
        constraints = [models.CheckConstraint(check=Q(balance__gte=0), name='wallet_balance_non_negative')]

    def __str__(self):
        return f'{self.user.email} : {self.balance} DC'


class ImmutableQuerySet(models.QuerySet):
    """Interdit aussi les modifications et suppressions en masse du registre."""

    def update(self, **kwargs):
        raise ValueError('Le registre est en lecture seule.')

    def delete(self):
        raise ValueError('Le registre est en lecture seule.')

    def bulk_update(self, *args, **kwargs):
        raise ValueError('Le registre est en lecture seule.')


class DCTransaction(models.Model):
    """Ligne du registre : on n'efface et on ne modifie jamais. Le solde est la somme du registre."""

    class Kind(models.TextChoices):
        RECHARGE = 'recharge', 'Recharge'
        PURCHASE = 'purchase', 'Achat de contenu'
        SALE = 'sale', 'Vente de contenu'
        REWARD = 'reward', 'Récompense'
        BONUS = 'bonus', 'Bonus'
        REFERRAL = 'referral', 'Parrainage'
        SHIELD = 'shield', 'Protection de série'
        SUBSCRIPTION = 'subscription', 'Abonnement'
        REFUND = 'refund', 'Remboursement'
        ADJUSTMENT = 'adjustment', 'Ajustement administrateur'

    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT, related_name='transactions')
    kind = models.CharField(max_length=16, choices=Kind.choices)
    amount = models.BigIntegerField('Montant (DC)', help_text='Positif = crédit, négatif = débit')
    balance_after = models.PositiveBigIntegerField('Solde après')
    description = models.CharField(max_length=255, blank=True)
    reference = models.CharField('Référence', max_length=64, blank=True,
                                 help_text="Ex. contenu ou commande concernés")
    idempotency_key = models.CharField(max_length=120, unique=True, null=True, blank=True,
                                       help_text="Empêche d'appliquer deux fois la même opération")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = ImmutableQuerySet.as_manager()

    class Meta:
        verbose_name = "Mouvement de DC"
        verbose_name_plural = "Mouvements de DC (journal)"
        ordering = ['-created_at', '-id']
        constraints = [models.CheckConstraint(check=~Q(amount=0), name='dctransaction_amount_non_zero')]

    def __str__(self):
        return f'{self.get_kind_display()} {self.amount:+d} DC'

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError('Le registre est en lecture seule : une transaction ne se modifie pas.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError('Le registre est en lecture seule : une transaction ne se supprime pas.')
