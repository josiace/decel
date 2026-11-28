from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils.text import slugify


class CatalogItem(models.Model):
    """Base commune : un élément du catalogue peut être créé par un contributeur."""
    name = models.CharField('Nom', max_length=100, unique=True)
    is_active = models.BooleanField('Actif', default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name='+', verbose_name='Créé par')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True

    def __str__(self):
        return self.name


class Subject(CatalogItem):
    slug = models.SlugField(max_length=110, unique=True, blank=True)
    description = models.TextField('Description', blank=True)
    icon = models.CharField('Icône (emoji)', max_length=16, blank=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Matière'
        verbose_name_plural = 'Matières'

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name) or 'matiere'
            slug, n = base, 2
            while Subject.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f'{base}-{n}', n + 1
            self.slug = slug
        super().save(*args, **kwargs)


class Country(CatalogItem):
    code = models.CharField('Code', max_length=3, unique=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Pays'
        verbose_name_plural = 'Pays'

    def save(self, *args, **kwargs):
        self.code = (self.code or '').upper()
        super().save(*args, **kwargs)


class Track(CatalogItem):
    """Une faculté : Médecine, Pharmacie, Lycée... Elle regroupe des classes (années d'étude)."""
    slug = models.SlugField(max_length=110, unique=True, blank=True)
    order = models.PositiveIntegerField("Ordre d'affichage", default=0)

    class Meta:
        ordering = ['order', 'name']
        verbose_name = 'Faculté'
        verbose_name_plural = 'Facultés'

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name) or 'filiere'
            slug, n = base, 2
            while Track.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f'{base}-{n}', n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse('content:track', kwargs={'slug': self.slug})


class GradeLevel(CatalogItem):
    """Une année / classe, rattachée à une faculté (« 3e année » de Médecine). Sans faculté : valable partout."""
    name = models.CharField('Nom', max_length=100)  # le même nom peut exister dans deux facultés
    track = models.ForeignKey(Track, verbose_name='Faculté', null=True, blank=True, on_delete=models.PROTECT, related_name='grades')
    order = models.PositiveIntegerField('Ordre d\'affichage', default=0)

    class Meta:
        ordering = ['track__order', 'track__name', 'order', 'name']
        verbose_name = 'Classe'
        verbose_name_plural = 'Classes'
        constraints = [
            models.UniqueConstraint(Lower('name'), 'track', condition=models.Q(track__isnull=False), name='grade_unique_name_in_track'),
            models.UniqueConstraint(Lower('name'), condition=models.Q(track__isnull=True), name='grade_unique_name_without_track'),
        ]

    def __str__(self):
        return f'{self.track.name} — {self.name}' if self.track_id else self.name

    @property
    def slug(self):
        return slugify(self.name) or 'niveau'

    def get_absolute_url(self):
        return reverse('content:grade', kwargs={'pk': self.pk, 'slug': self.slug})
