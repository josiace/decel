"""Apparence du site, modifiable depuis l'admin : thèmes de couleurs et images de la page d'accueil.

Les images sont gardées dans la base de données (petites, converties en WebP) : elles survivent aux
redéploiements d'un hébergeur gratuit dont le disque est effacé, sans dépendre d'un stockage externe.
"""
import io

from django.core.cache import cache
from django.core.validators import RegexValidator
from django.db import models
from django.templatetags.static import static
from django.utils import timezone

HEX = RegexValidator(r'^#[0-9A-Fa-f]{6}$', 'Écris une couleur au format #RRGGBB, par exemple #E6C56E.')
CACHE_KEY = 'site-appearance-v2'


def _clear_cache():
    cache.delete_many([CACHE_KEY, f'{CACHE_KEY}-css'])


class Theme(models.Model):
    """Un thème de couleurs : chaque couleur a une valeur en mode clair et une en mode sombre.

    Le thème « par défaut » est celui du site. Les thèmes cochés « Proposé aux abonnés » peuvent être
    choisis par les abonnés. Les couleurs des types de contenu viennent toujours du thème par défaut.
    """

    name = models.CharField('Nom', max_length=40, unique=True)
    is_default = models.BooleanField('Thème du site', default=False,
                                     help_text='Un seul thème est celui du site. Les autres se choisissent par les abonnés.')
    is_selectable = models.BooleanField('Proposé aux abonnés', default=True)
    light = models.JSONField('Couleurs du mode clair', default=dict, blank=True)
    dark = models.JSONField('Couleurs du mode sombre', default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Thème de couleurs'
        verbose_name_plural = 'Thèmes de couleurs'
        ordering = ['-is_default', 'name']

    def __str__(self):
        return self.name + (' (thème du site)' if self.is_default else '')

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_default:
            Theme.objects.exclude(pk=self.pk).filter(is_default=True).update(is_default=False)
        elif not Theme.objects.filter(is_default=True).exists():
            Theme.objects.filter(pk=self.pk).update(is_default=True)
            self.is_default = True
        _clear_cache()

    def delete(self, *args, **kwargs):
        if self.is_default:
            return
        super().delete(*args, **kwargs)
        _clear_cache()

    @classmethod
    def site_theme(cls):
        return cls.objects.filter(is_default=True).first() or cls.objects.order_by('pk').first()

    def values(self, mode):
        from . import themes
        return themes.merged(self.light if mode == 'light' else self.dark, mode)


def site_css(theme=None, accent=None):
    """CSS des couleurs (clair + sombre). Le thème du site est mis en cache ; les types de contenu viennent de lui."""
    from . import themes
    key = f'{CACHE_KEY}-css'
    base = cache.get(key)
    if base is None:
        site = Theme.site_theme()
        base = {'light': site.light if site else {}, 'dark': site.dark if site else {}}
        cache.set(key, base, 600)
    if theme is None and not accent:
        return themes.build_css(base['light'], base['dark'])
    light, dark = dict(theme.light if theme else base['light']), dict(theme.dark if theme else base['dark'])
    for k in themes.TYPE_KEYS:  # les repères de types restent ceux du site
        for stored, mode in ((light, 'light'), (dark, 'dark')):
            if k in base[mode]:
                stored[k] = base[mode][k]
            else:
                stored.pop(k, None)
    return themes.build_css(light, dark, accent)


class HomeImage(models.Model):
    """Une image de la page d'accueil (une par emplacement)."""

    SLOTS = [
        ('hero', 'Grande photo du haut de la page'),
        ('group', 'Carte « Apprends en groupe »'),
        ('revise', 'Carte « Révise sans tout relire »'),
        ('program', 'Carte « Trouve ton programme »'),
        ('cta', 'Bandeau « Prêt à réviser ? »'),
    ]
    DEFAULTS = {
        'hero': None,
        'group': 'img/photos/apprendre-en-groupe.webp',
        'revise': 'img/photos/reviser.webp',
        'program': 'img/photos/etudiante-livre.webp',
        'cta': 'img/photos/groupe-campus.webp',
    }
    MAX_SIDE = 1400

    slot = models.CharField('Emplacement', max_length=10, choices=SLOTS, unique=True)
    data = models.BinaryField(editable=False, default=b'')
    alt = models.CharField('Description (pour l\'accessibilité et Google)', max_length=160, blank=True)
    updated_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        verbose_name = 'Image de la page d\'accueil'
        verbose_name_plural = 'Images de la page d\'accueil'
        ordering = ['slot']

    def __str__(self):
        return dict(self.SLOTS).get(self.slot, self.slot)

    def set_image(self, uploaded):
        """Réduit l'image (côté max 1400 px) et la garde en WebP."""
        from PIL import Image, ImageOps
        uploaded.seek(0)
        img = ImageOps.exif_transpose(Image.open(uploaded))
        img.thumbnail((self.MAX_SIDE, self.MAX_SIDE))
        buf = io.BytesIO()
        img.convert('RGB').save(buf, format='WEBP', quality=80, method=4)
        self.data = buf.getvalue()
        self.updated_at = timezone.now()

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        _clear_cache()

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)
        _clear_cache()


def appearance():
    """Couleurs + adresses des images, mis en cache (vidé à chaque enregistrement dans l'admin)."""
    data = cache.get(CACHE_KEY)
    if data is None:
        from django.urls import reverse
        images, alts = {}, {}
        custom = {i.slot: i for i in HomeImage.objects.all() if bytes(i.data or b'')}
        for slot, _ in HomeImage.SLOTS:
            if slot in custom:
                images[slot] = f"{reverse('core:home_image', args=[slot])}?v={int(custom[slot].updated_at.timestamp())}"
                alts[slot] = custom[slot].alt
            elif HomeImage.DEFAULTS[slot]:
                images[slot] = static(HomeImage.DEFAULTS[slot])
        data = {'images': images, 'alts': alts}
        cache.set(CACHE_KEY, data, 600)
    return data


class HelpGuide(models.Model):
    """Aide « Comment faire » d'un outil de la page Créer : quelques étapes et, si on veut, une courte vidéo YouTube."""
    key = models.SlugField('Outil', max_length=30, unique=True, editable=False)
    title = models.CharField('Titre', max_length=80)
    summary = models.CharField('En une phrase', max_length=160, blank=True)
    steps = models.TextField('Étapes', help_text='Une étape par ligne. Garde-les courtes : elles se lisent sur téléphone.')
    video_url = models.URLField('Vidéo YouTube (facultatif)', max_length=200, blank=True,
                                help_text='Colle le lien. Une vidéo de 30 à 60 secondes suffit. Laisse vide pour ne montrer que les étapes.')
    order = models.PositiveSmallIntegerField('Ordre', default=0)
    is_active = models.BooleanField('Affichée', default=True)

    class Meta:
        ordering = ['order', 'title']
        verbose_name = 'Aide « Comment faire »'
        verbose_name_plural = 'Aides « Comment faire »'

    def __str__(self):
        return self.title

    @property
    def step_list(self):
        return [line.strip() for line in self.steps.splitlines() if line.strip()]
