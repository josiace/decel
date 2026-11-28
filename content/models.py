import os

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils.text import slugify

from core.storage import get_private_storage

MAX_PRICE_DC = 100_000
PDF_EXT = ('.pdf',)
IMAGE_EXT = ('.jpg', '.jpeg', '.png', '.webp')
OFFICE_EXT = ('.doc', '.docx', '.ppt', '.pptx')


class Content(models.Model):
    """Un cours, un TD ou le corrigé d'un TD : un seul modèle pour les trois."""

    class Kind(models.TextChoices):
        COURSE = 'course', 'Cours'
        TD = 'td', 'TD'
        SUMMARY = 'summary', 'Résumé'
        PAST_PAPER = 'past_paper', 'Ancien sujet'
        VIDEO = 'video', 'Vidéo'
        CORRECTION = 'correction', 'Corrigé'

    class Session(models.TextChoices):
        FIRST = '1', '1re session'
        SECOND = '2', '2e session (rattrapage)'

    class Status(models.TextChoices):
        DRAFT = 'draft', 'Brouillon'
        PENDING = 'pending', 'En attente de validation'
        PUBLISHED = 'published', 'Publié'
        ARCHIVED = 'archived', 'Archivé'

    kind = models.CharField(max_length=12, choices=Kind.choices)
    title = models.CharField('Titre', max_length=200)
    slug = models.SlugField(max_length=220, blank=True)
    description = models.TextField('Description', blank=True, help_text='Texte simple, visible par tous.')
    body = models.TextField('Texte à lire dans l\'application', blank=True, help_text='Texte simple (facultatif si tu envoies un fichier).')
    file = models.FileField('Fichier', upload_to='content/%Y/%m/', storage=get_private_storage, blank=True, max_length=255)
    youtube_id = models.CharField('Identifiant YouTube', max_length=11, blank=True)
    channel_name = models.CharField('Chaîne YouTube', max_length=100, blank=True, help_text='Le nom du créateur : il est affiché sous la vidéo.')
    academic_year = models.CharField('Année universitaire', max_length=9, blank=True, db_index=True,
                                     help_text='Ex. : 2023-2024. Pour les anciens sujets.')
    session = models.CharField('Session', max_length=1, choices=Session.choices, blank=True)
    review_note = models.CharField('Message de l\'équipe', max_length=300, blank=True)
    expected_file = models.CharField('PDF attendu', max_length=255, blank=True,
                                     help_text="Nom du fichier indiqué dans le CSV : sert à rattacher automatiquement le PDF quand tu le déposes.")
    subject = models.ForeignKey('catalog.Subject', verbose_name='Matière', on_delete=models.PROTECT, related_name='contents')
    country = models.ForeignKey('catalog.Country', verbose_name='Pays', null=True, blank=True,
                                on_delete=models.SET_NULL, related_name='contents')
    grade_level = models.ForeignKey('catalog.GradeLevel', verbose_name='Classe', null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name='contents')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='contents')
    chapter = models.ForeignKey('exams.Chapter', verbose_name='Chapitre', null=True, blank=True, on_delete=models.SET_NULL,
                                related_name='contents',
                                help_text='Le chapitre auquel ce contenu se rattache dans le parcours « Apprendre ».')
    td = models.ForeignKey('self', null=True, blank=True, on_delete=models.CASCADE, related_name='corrections',
                           limit_choices_to={'kind__in': ['td', 'past_paper']})
    course = models.ForeignKey('self', verbose_name='Cours lié', null=True, blank=True, on_delete=models.SET_NULL,
                               related_name='linked_items', limit_choices_to={'kind': 'course'},
                               help_text='Le cours (PDF ou texte) que l\'élève peut ouvrir directement depuis ce TD ou ce résumé.')
    price_dc = models.PositiveIntegerField('Prix (DC)', default=0,
                                           validators=[MinValueValidator(0), MaxValueValidator(MAX_PRICE_DC)],
                                           help_text='0 = gratuit')
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-published_at', '-created_at']
        verbose_name = 'Contenu'
        verbose_name_plural = 'Contenus'
        indexes = [models.Index(fields=['status', 'kind', 'subject']),
                   models.Index(fields=['status', 'grade_level', 'subject'], name='content_browse_idx'),
                   models.Index(fields=['author', 'status'], name='content_author_status_idx'),
                   models.Index(fields=['chapter', 'status'], name='content_chapter_status_idx')]
        constraints = [
            models.CheckConstraint(check=Q(price_dc__lte=MAX_PRICE_DC), name='content_price_max'),
            models.CheckConstraint(check=~Q(kind='course') | Q(course__isnull=True), name='content_course_has_no_course'),
            models.CheckConstraint(check=~Q(kind='past_paper') | Q(price_dc=0), name='content_past_paper_free'),
            models.CheckConstraint(check=~Q(kind='video') | Q(price_dc=0), name='content_video_free'),
            models.CheckConstraint(
                check=(Q(kind='correction', td__isnull=False) | (~Q(kind='correction') & Q(td__isnull=True))),
                name='content_correction_has_td'),
        ]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)[:200] or 'contenu'
        self._default_chapter()
        super().save(*args, **kwargs)

    def _default_chapter(self):
        """Sans chapitre indiqué (import CSV, ancien contenu) : un résumé, TD ou vidéo prend celui de son cours ;
        un cours devient son propre chapitre (titre du cours). Anciens sujets et corrigés n'ont pas de chapitre."""
        if self.chapter_id or self.kind in (self.Kind.PAST_PAPER, self.Kind.CORRECTION):
            return
        if self.kind == self.Kind.COURSE:
            from exams.models import Chapter
            self.chapter = Chapter.get_or_create_for(self.subject, self.title, grade=self.grade_level, user=self.author)
        elif self.course_id and self.course.chapter_id:
            self.chapter_id = self.course.chapter_id

    def get_absolute_url(self):
        return reverse('content:detail', kwargs={'pk': self.pk, 'slug': self.slug})

    @property
    def place(self):
        """Chemin complet : Médecine › 3e année › Pharmaco (les morceaux inconnus sont omis)."""
        g = self.grade_level
        parts = [g.track.name if g and g.track_id else None, g.name if g else None, self.subject.name]
        return ' › '.join(p for p in parts if p)

    @property
    def format_label(self):
        """Comment le contenu se présente : PDF, Photo, Texte écrit, Document, Vidéo YouTube."""
        import os
        if self.youtube_id:
            return 'Vidéo YouTube'
        if self.file:
            ext = os.path.splitext(self.file.name)[1].lower()
            return 'PDF' if ext in PDF_EXT else 'Photo' if ext in IMAGE_EXT else 'Document'
        return 'Texte écrit' if self.body else ''

    @property
    def period(self):
        """« 2023-2024, 1re session » pour un ancien sujet."""
        return ', '.join(p for p in (self.academic_year, self.get_session_display() if self.session else '') if p)

    @property
    def excerpt(self):
        """Aperçu public (texte brut, ~300 caractères) : donne du texte à lire et à indexer sans livrer le contenu."""
        import re
        text = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>|[#*_`>]', ' ', self.body or '')).strip()
        if len(text) <= 300:
            return text
        return text[:300].rsplit(' ', 1)[0] + '…'

    @property
    def linked_course(self):
        """Le cours à proposer à l'élève : celui du TD, ou celui du TD d'un corrigé. Rien si le cours n'est pas publié."""
        c = self.course or (self.td.course if self.td_id and self.td else None)
        return c if c and c.status == Content.Status.PUBLISHED else None

    @property
    def is_free(self):
        return self.price_dc == 0

    @property
    def file_ext(self):
        return os.path.splitext(self.file.name)[1].lower() if self.file else ''

    @property
    def file_type(self):
        ext = self.file_ext
        if ext in PDF_EXT:
            return 'pdf'
        if ext in IMAGE_EXT:
            return 'image'
        return 'other' if ext else ''

    @property
    def has_material(self):
        return bool(self.file) or bool(self.body.strip()) or bool(self.youtube_id)

    @property
    def thumbnail_url(self):
        return f'https://i.ytimg.com/vi/{self.youtube_id}/hqdefault.jpg'

    @property
    def embed_url(self):
        return f'https://www.youtube-nocookie.com/embed/{self.youtube_id}?rel=0&autoplay=1'

    @property
    def watch_url(self):
        return f'https://www.youtube.com/watch?v={self.youtube_id}'


class Purchase(models.Model):
    """Achat d'un contenu payant. Un seul achat par utilisateur et par contenu."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='purchases')
    content = models.ForeignKey(Content, on_delete=models.PROTECT, related_name='purchases')
    price_paid = models.PositiveIntegerField('Prix payé (DC)', help_text='Prix au moment de l\'achat : ne change jamais')
    transaction = models.OneToOneField('wallet.DCTransaction', null=True, blank=True, on_delete=models.PROTECT,
                                       related_name='purchase')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Achat de contenu"
        verbose_name_plural = "Achats de contenus"
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['user', 'content'], name='one_purchase_per_user_content')]


class Completion(models.Model):
    """Contenu terminé par un utilisateur (déclenche la progression, une seule fois)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='completions')
    content = models.ForeignKey(Content, on_delete=models.CASCADE, related_name='completions')
    completed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Leçon terminée"
        verbose_name_plural = "Leçons terminées"
        constraints = [models.UniqueConstraint(fields=['user', 'content'], name='one_completion_per_user_content')]


class Review(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='reviews')
    content = models.ForeignKey(Content, on_delete=models.CASCADE, related_name='reviews')
    rating = models.PositiveSmallIntegerField('Note', validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.CharField('Commentaire', max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Avis"
        verbose_name_plural = "Avis"
        ordering = ['-updated_at']
        constraints = [
            models.UniqueConstraint(fields=['user', 'content'], name='one_review_per_user_content'),
            models.CheckConstraint(check=Q(rating__gte=1, rating__lte=5), name='review_rating_1_5'),
        ]


class PendingFile(models.Model):
    """Un fichier déposé en lot, en attente d'être rattaché à un contenu (supprimé après 24 h)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='pending_files')
    batch = models.CharField(max_length=32, db_index=True)
    name = models.CharField(max_length=255)
    file = models.FileField(upload_to='pending/%Y/%m/', storage=get_private_storage, max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def delete_with_file(self):
        if self.file:
            self.file.delete(save=False)
        self.delete()
