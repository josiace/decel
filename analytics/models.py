from django.conf import settings
from django.db import models


class Pageview(models.Model):
    """Une page vue. Ni adresse IP ni navigateur complet : seulement un identifiant de visiteur qui change chaque jour."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    path = models.CharField(max_length=200)
    route = models.CharField(max_length=80, blank=True)
    obj_type = models.CharField(max_length=12, blank=True)   # content / exam
    obj_id = models.PositiveIntegerField(null=True, blank=True)
    visitor = models.CharField(max_length=16, db_index=True)  # empreinte du jour, non réversible
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    referrer_host = models.CharField(max_length=100, blank=True)
    utm_source = models.CharField(max_length=60, blank=True)
    utm_medium = models.CharField(max_length=60, blank=True)
    utm_campaign = models.CharField(max_length=60, blank=True)
    device = models.CharField(max_length=8, blank=True)       # mobile / tablet / desktop

    class Meta:
        verbose_name = 'Page vue'
        verbose_name_plural = 'Pages vues'
        indexes = [models.Index(fields=['route', 'created_at'])]

    def __str__(self):
        return f'{self.created_at:%d/%m %H:%M} {self.path}'


class SearchQuery(models.Model):
    """Ce que les élèves cherchent : sert à savoir quels contenus créer en priorité."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    q = models.CharField(max_length=100)
    scope = models.CharField(max_length=8)                    # content / exam
    results = models.PositiveIntegerField(default=0)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')

    class Meta:
        verbose_name = 'Recherche'
        verbose_name_plural = 'Recherches'

    def __str__(self):
        return self.q
