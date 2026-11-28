from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q


class PromoCode(models.Model):
    """Un code que l'équipe crée et partage. Il offre soit des DC, soit des jours d'abonnement."""

    class Kind(models.TextChoices):
        DC = 'dc', 'DC offerts'
        DAYS = 'days', "Jours d'abonnement offerts"

    code = models.CharField(max_length=30, unique=True, validators=[RegexValidator(r'^[A-Z0-9_-]{3,30}$', 'Lettres, chiffres, - et _ (3 à 30).')],
                            help_text='Écrit en majuscules automatiquement.')
    kind = models.CharField('Offre', max_length=8, choices=Kind.choices)
    value = models.PositiveIntegerField('Quantité', validators=[MinValueValidator(1), MaxValueValidator(10000)],
                                        help_text='Nombre de DC, ou nombre de jours selon le type.')
    max_uses = models.PositiveIntegerField("Utilisations maximum (au total)", validators=[MinValueValidator(1)], default=100)
    expires_at = models.DateTimeField("Valable jusqu'au", null=True, blank=True, help_text='Vide = sans date de fin.')
    is_active = models.BooleanField('Actif', default=True)
    note = models.CharField('Note interne', max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Code promo"
        verbose_name_plural = "Codes promo"
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(check=Q(value__gte=1), name='promo_value_positive'),
            models.CheckConstraint(check=Q(max_uses__gte=1), name='promo_max_uses_positive'),
            models.CheckConstraint(check=Q(kind__in=['dc', 'days']), name='promo_kind_valid'),
        ]

    def save(self, *args, **kwargs):
        self.code = (self.code or '').strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.code} ({self.get_kind_display()} : {self.value})'

    @property
    def uses(self):
        return self.redemptions.count()


class Redemption(models.Model):
    """Une utilisation d'un code par une personne. Une personne ne peut utiliser un même code qu'une fois."""
    code = models.ForeignKey(PromoCode, on_delete=models.PROTECT, related_name='redemptions')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='promo_redemptions')
    kind = models.CharField(max_length=8)
    value = models.PositiveIntegerField()  # copie : ne change jamais, même si le code est modifié plus tard
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Utilisation de code promo"
        verbose_name_plural = "Utilisations de codes promo"
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['code', 'user'], name='one_redemption_per_user_code')]


class PromoFailure(models.Model):
    """Un essai raté : sert à bloquer ceux qui devinent des codes."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='promo_failures')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
