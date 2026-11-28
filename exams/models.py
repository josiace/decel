from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from core.storage import get_private_storage

from .scoring import INHERIT, SOFT, STRICT


class ExamSettings(models.Model):
    """Réglages globaux des examens (une seule ligne). Modifiable par l'admin."""

    grading_mode = models.CharField('Notation par défaut', max_length=6, default=STRICT,
                                    choices=[(STRICT, 'Tout ou rien'), (SOFT, 'Souple : moitié des points si aucune mauvaise réponse')],
                                    help_text='Chaque question peut avoir son propre réglage.')

    class Meta:
        verbose_name = 'Réglage des examens'
        verbose_name_plural = 'Réglage des examens'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass  # la ligne de réglage ne se supprime pas

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return 'Réglage des examens'


class Exam(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', 'Brouillon'
        PENDING = 'pending', 'En attente de validation'
        PUBLISHED = 'published', 'Publié'
        ARCHIVED = 'archived', 'Archivé'

    title = models.CharField('Titre', max_length=200)
    slug = models.SlugField(max_length=220, blank=True)
    description = models.TextField('Description', blank=True)
    subject = models.ForeignKey('catalog.Subject', verbose_name='Matière', on_delete=models.PROTECT, related_name='exams')
    country = models.ForeignKey('catalog.Country', verbose_name='Pays', null=True, blank=True,
                                on_delete=models.SET_NULL, related_name='exams')
    grade_level = models.ForeignKey('catalog.GradeLevel', verbose_name='Classe', null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name='exams')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='exams')
    course = models.ForeignKey('content.Content', verbose_name='Cours lié', null=True, blank=True, on_delete=models.SET_NULL,
                               related_name='linked_exams', limit_choices_to={'kind': 'course'},
                               help_text="Le cours que l'élève peut ouvrir directement depuis cet examen (pour réviser).")
    chapter = models.ForeignKey('exams.Chapter', verbose_name='Chapitre', null=True, blank=True, on_delete=models.SET_NULL,
                                related_name='exams', help_text='Le chapitre auquel cet examen se rattache dans le parcours « Apprendre ».')
    review_note = models.CharField('Message de l\'équipe', max_length=300, blank=True)
    duration_minutes = models.PositiveSmallIntegerField('Durée (minutes)', default=0,
                                                        validators=[MaxValueValidator(600)], help_text='0 = sans limite')
    passing_percent = models.PositiveSmallIntegerField('Seuil de réussite (%)', default=60,
                                                       validators=[MaxValueValidator(100)])
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-published_at', '-created_at']
        verbose_name = 'Examen'
        indexes = [models.Index(fields=['status', 'subject']),
                   models.Index(fields=['status', 'grade_level', 'subject'], name='exam_browse_idx'),
                   models.Index(fields=['author', 'status'], name='exam_author_status_idx')]

    def __str__(self):
        return self.title

    @property
    def place(self):
        g = self.grade_level
        parts = [g.track.name if g and g.track_id else None, g.name if g else None, self.subject.name]
        return ' › '.join(p for p in parts if p)

    @property
    def linked_course(self):
        c = self.course
        return c if c and c.status == 'published' else None

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)[:200] or 'examen'
        if not self.chapter_id and self.course_id and self.course.chapter_id:
            self.chapter_id = self.course.chapter_id   # sans chapitre indiqué : celui du cours lié
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse('exams:detail', kwargs={'pk': self.pk, 'slug': self.slug})


class Chapter(models.Model):
    """Chapitre d'une matière dans une classe (Pharmacologie, 3e année, « Chapitre 3 : Antibiotiques »).

    C'est le point de regroupement du parcours « Apprendre » : leçons (cours de plusieurs professeurs possibles), résumés, TD,
    examens et vidéos s'y rattachent. Il sert aussi aux analyses de points faibles (questions d'examen)."""
    subject = models.ForeignKey('catalog.Subject', verbose_name='Matière', on_delete=models.CASCADE, related_name='chapters')
    grade_level = models.ForeignKey('catalog.GradeLevel', verbose_name='Classe', null=True, blank=True,
                                    on_delete=models.CASCADE, related_name='chapters')
    name = models.CharField('Titre du chapitre', max_length=100)
    number = models.PositiveSmallIntegerField('Numéro', default=0, help_text='0 = sans numéro (classé par ordre alphabétique après les numérotés).')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ['name']
        verbose_name = 'Chapitre'
        verbose_name_plural = 'Chapitres'
        indexes = [models.Index(fields=['subject', 'grade_level'], name='chapter_subject_grade_idx')]
        constraints = [
            models.UniqueConstraint(Lower('name'), 'subject', 'grade_level', condition=Q(grade_level__isnull=False),
                                    name='unique_chapter_per_subject_grade_ci'),
            models.UniqueConstraint(Lower('name'), 'subject', condition=Q(grade_level__isnull=True),
                                    name='unique_chapter_per_subject_ci'),
        ]

    def __str__(self):
        return self.label

    @property
    def label(self):
        return f'Chapitre {self.number} : {self.name}' if self.number and not self.name.lower().startswith(('chapitre', 'chap')) else self.name

    @property
    def sort_key(self):
        return (self.number == 0, self.number, self.name.casefold())

    @property
    def slug(self):
        return slugify(self.name)[:80] or 'chapitre'

    def get_absolute_url(self):
        return reverse('content:chapter', kwargs={'pk': self.pk, 'slug': self.slug})

    @staticmethod
    def parse_name(raw):
        """« Chapitre 3 - Antibiotiques » -> (3, 'Antibiotiques') ; « 3. Antibiotiques » idem ; « Antibiotiques » -> (0, …) ;
        « Chapitre 3 » seul -> (3, 'Chapitre 3')."""
        import re
        text = ' '.join((raw or '').split())
        m = re.match(r'^(?:chapitre|chap\.?|ch\.?)\s*(\d{1,3})\s*(?:[-–—:.)]\s*|\s+)?(.*)$', text, flags=re.I)
        if not m:
            m = re.match(r'^(\d{1,3})\s*[-–—:.)]\s*(.+)$', text)
        if not m:
            return 0, text[:100]
        number, rest = int(m.group(1)), m.group(2).strip()
        return number, (rest or text)[:100]

    @classmethod
    def get_or_create_for(cls, subject, name, grade=None, user=None):
        """Retrouve le chapitre (sans tenir compte des majuscules, espaces, ni du « Chapitre N » devant) ou le crée. Vide -> None.
        Un chapitre déjà numéroté N de la même matière et classe est réutilisé si on redonne ce numéro : évite les doublons."""
        number, title = cls.parse_name(name)
        if not title:
            return None
        base = cls.objects.filter(subject=subject, grade_level=grade)
        found = base.filter(name__iexact=title).first()
        if found is None and number:
            found = base.filter(number=number).first()
        if found is not None:
            if number and not found.number:
                found.number = number
                found.save(update_fields=['number'])
            return found
        return cls.objects.create(subject=subject, grade_level=grade, name=title, number=number, created_by=user)


class Question(models.Model):
    class Mode(models.TextChoices):
        INHERIT = INHERIT, 'Suivre le réglage global'
        STRICT = STRICT, 'Tout ou rien'
        SOFT = SOFT, 'Souple'

    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name='questions')
    position = models.PositiveIntegerField('Ordre', default=0)
    text = models.TextField('Énoncé')
    image = models.ImageField('Photo', upload_to='exams/%Y/%m/', storage=get_private_storage, blank=True, max_length=255)
    explanation = models.TextField('Explication de la correction', blank=True)
    chapter = models.ForeignKey(Chapter, verbose_name='Chapitre', null=True, blank=True, on_delete=models.SET_NULL, related_name='questions')
    points = models.PositiveSmallIntegerField('Points', default=1, validators=[MinValueValidator(1), MaxValueValidator(20)])
    grading_mode = models.CharField('Notation', max_length=7, choices=Mode.choices, default=Mode.INHERIT)

    class Meta:
        verbose_name = "Question d'examen"
        verbose_name_plural = "Questions d'examen"
        ordering = ['position', 'pk']

    def __str__(self):
        return self.text[:60]


class Choice(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='choices')
    position = models.PositiveIntegerField('Ordre', default=0)
    text = models.CharField('Proposition', max_length=500)
    is_correct = models.BooleanField('Bonne réponse', default=False)

    class Meta:
        ordering = ['position', 'pk']

    def __str__(self):
        return self.text[:60]


class Attempt(models.Model):
    class Status(models.TextChoices):
        IN_PROGRESS = 'in_progress', 'En cours'
        SUBMITTED = 'submitted', 'Terminée'

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='attempts')
    exam = models.ForeignKey(Exam, on_delete=models.PROTECT, related_name='attempts')
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.IN_PROGRESS)
    started_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    # Notes en DEMI-POINTS (entiers), figées à la remise.
    score_half = models.PositiveIntegerField(default=0)
    max_half = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "Tentative d'examen"
        verbose_name_plural = "Tentatives d'examen"
        ordering = ['-started_at']
        constraints = [
            # une seule tentative en cours par élève et par examen (garanti par la base)
            models.UniqueConstraint(fields=['user', 'exam'], condition=Q(status='in_progress'),
                                    name='one_open_attempt_per_user_exam'),
            models.CheckConstraint(check=Q(score_half__lte=models.F('max_half')), name='attempt_score_le_max'),
        ]

    @property
    def percent(self):
        # Affichage : arrondi au plus proche, en entiers (pas de décimaux).
        return (self.score_half * 100 + self.max_half // 2) // self.max_half if self.max_half else 0

    @property
    def passed(self):
        # Décision EXACTE (jamais arrondie vers le haut) : 66,67 % ne valide pas un seuil de 67 %.
        return (self.status == self.Status.SUBMITTED and self.max_half > 0
                and self.score_half * 100 >= self.exam.passing_percent * self.max_half)


class AttemptAnswer(models.Model):
    """Réponse à une question. À la remise, tout est figé : la correction ne bouge plus si l'examen est modifié."""

    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name='answers')
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='answers')
    selected = models.JSONField(default=list)          # identifiants des propositions cochées
    correct = models.JSONField(default=list, blank=True)  # bonnes réponses au moment de la remise
    points = models.PositiveSmallIntegerField(default=0)  # points de la question au moment de la remise
    mode_used = models.CharField(max_length=6, blank=True)  # règle appliquée au moment de la remise
    score_half = models.PositiveIntegerField(default=0)
    is_fully_correct = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['attempt', 'question'], name='one_answer_per_question')]
