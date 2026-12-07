import hashlib

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.crypto import get_random_string


class ApiToken(models.Model):
    """Jeton de l'API mobile. Seul le hachage SHA-256 est stocké :
    une fuite de la base ne permet pas de se connecter.
    Un compte peut avoir plusieurs jetons (téléphone, tablette),
    chacun révocable séparément par /api/auth/deconnexion/."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name='api_tokens')
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Jeton d'API"
        verbose_name_plural = "Jetons d'API"

    def __str__(self):
        return f"Jeton de {self.user.email} ({self.created_at:%d/%m/%Y})"

    @staticmethod
    def _hash(raw):
        return hashlib.sha256(raw.encode()).hexdigest()

    @classmethod
    def issue(cls, user):
        """Crée un jeton et renvoie (ligne, valeur_en_clair). La valeur en clair
        n'est visible qu'à la création : l'app mobile doit la conserver."""
        raw = get_random_string(48)
        return cls.objects.create(user=user, token_hash=cls._hash(raw)), raw

    @classmethod
    def authenticate(cls, raw):
        """Renvoie l'utilisateur du jeton, ou None. Met à jour la dernière utilisation."""
        if not raw or len(raw) > 128:
            return None
        token = cls.objects.select_related('user').filter(token_hash=cls._hash(raw)).first()
        if token is None:
            return None
        cls.objects.filter(pk=token.pk).update(last_used_at=timezone.now())
        return token.user
