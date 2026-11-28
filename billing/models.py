from django.conf import settings
from django.db import models
from django.db.models import Q


class DCPack(models.Model):
    """Pack de DC à acheter. Prix modifiable dans l'administration."""
    name = models.CharField('Nom', max_length=60)
    price_fcfa = models.PositiveIntegerField('Prix (FCFA)')
    dc = models.PositiveIntegerField('DC reçus (bonus compris)')
    is_active = models.BooleanField('Actif', default=True)
    position = models.PositiveSmallIntegerField('Ordre', default=0)

    class Meta:
        ordering = ['position', 'price_fcfa']
        verbose_name = 'Pack de DC'
        verbose_name_plural = 'Packs de DC'
        constraints = [models.CheckConstraint(check=Q(price_fcfa__gt=0, dc__gt=0), name='pack_positive')]

    def __str__(self):
        return f'{self.name} : {self.dc} DC pour {self.price_fcfa} FCFA'


class Plan(models.Model):
    """Formule d'abonnement (débloque les graphiques et analyses). Prix modifiable dans l'administration."""
    name = models.CharField('Nom', max_length=60)
    price_fcfa = models.PositiveIntegerField('Prix (FCFA)')
    days = models.PositiveSmallIntegerField('Durée (jours)', help_text='30 = mensuel, 365 = annuel')
    is_active = models.BooleanField('Actif', default=True)
    position = models.PositiveSmallIntegerField('Ordre', default=0)

    class Meta:
        ordering = ['position', 'days']
        verbose_name = "Formule d'abonnement"
        verbose_name_plural = "Formules d'abonnement"
        constraints = [models.CheckConstraint(check=Q(price_fcfa__gt=0, days__gt=0), name='plan_positive')]

    def __str__(self):
        return f'{self.name} ({self.days} j) : {self.price_fcfa} FCFA'


class PaymentSettings(models.Model):
    """Numéros et consignes affichés à l'élève (une seule ligne, modifiable dans l'administration)."""
    orange_number = models.CharField('Numéro Orange Money', max_length=30, blank=True)
    moov_number = models.CharField('Numéro Moov Money', max_length=30, blank=True)
    wave_number = models.CharField('Numéro Wave', max_length=30, blank=True)
    account_name = models.CharField('Nom du compte', max_length=80, blank=True)
    instructions = models.TextField('Consignes', blank=True,
                                    default="Envoie le montant exact, puis recopie la référence de la transaction reçue par SMS.")
    contact = models.CharField('Contact en cas de souci (WhatsApp)', max_length=60, blank=True)

    class Meta:
        verbose_name = 'Réglage des paiements'
        verbose_name_plural = 'Réglage des paiements'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]

    def numbers(self):
        return [(label, n) for label, n in (('Orange Money', self.orange_number), ('Moov Money', self.moov_number),
                                            ('Wave', self.wave_number)) if n]

    def __str__(self):
        return 'Réglage des paiements'


class PaymentRequest(models.Model):
    """Demande de paiement faite par l'élève, à vérifier par l'équipe. Les montants sont COPIÉS au moment de la demande :
    changer un prix plus tard ne modifie jamais une demande en cours."""

    class Kind(models.TextChoices):
        RECHARGE = 'recharge', 'Recharge de DC'
        SUBSCRIPTION = 'subscription', 'Abonnement'

    class Method(models.TextChoices):
        ORANGE = 'orange', 'Orange Money'
        MOOV = 'moov', 'Moov Money'
        WAVE = 'wave', 'Wave'
        OTHER = 'other', 'Autre'

    class Status(models.TextChoices):
        PENDING = 'pending', 'En attente de vérification'
        APPROVED = 'approved', 'Validé'
        REJECTED = 'rejected', 'Refusé'

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='payment_requests')
    kind = models.CharField(max_length=12, choices=Kind.choices)
    pack = models.ForeignKey(DCPack, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    plan = models.ForeignKey(Plan, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    label = models.CharField(max_length=120)                       # copie du nom, lisible même si le pack disparaît
    amount_fcfa = models.PositiveIntegerField()
    dc = models.PositiveIntegerField(default=0)
    days = models.PositiveSmallIntegerField(default=0)
    method = models.CharField(max_length=8, choices=Method.choices)
    reference = models.CharField('Référence de la transaction', max_length=40)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    admin_note = models.CharField('Note', max_length=200, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Demande de paiement'
        verbose_name_plural = 'Demandes de paiement'
        constraints = [
            # une référence de transaction ne peut servir qu'une fois (sauf si la demande a été refusée : on peut corriger)
            models.UniqueConstraint(fields=['method', 'reference'], condition=~Q(status='rejected'), name='one_live_payment_per_reference'),
            models.CheckConstraint(check=Q(kind='recharge', dc__gt=0, days=0) | Q(kind='subscription', days__gt=0, dc=0), name='payment_kind_consistent'),
        ]

    def __str__(self):
        return f'{self.label} · {self.amount_fcfa} FCFA · {self.get_status_display()}'


class SubscriptionPeriod(models.Model):
    """Une période payée. L'abonnement est actif s'il existe une période qui couvre l'instant présent."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='subscription_periods')
    plan_name = models.CharField(max_length=60)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    payment = models.OneToOneField(PaymentRequest, null=True, blank=True, on_delete=models.SET_NULL, related_name='period')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Période d'abonnement"
        verbose_name_plural = "Périodes d'abonnement"
        ordering = ['-ends_at']
        constraints = [models.CheckConstraint(check=Q(ends_at__gt=models.F('starts_at')), name='period_ends_after_start')]
