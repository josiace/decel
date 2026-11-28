"""Messagerie équipe ↔ utilisateur, notifications et bandeaux d'annonce."""
from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class Thread(models.Model):
    """Une conversation privée entre un utilisateur et l'équipe DECEL."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name='Utilisateur', on_delete=models.CASCADE, related_name='threads')
    subject = models.CharField('Sujet', max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)
    last_message_at = models.DateTimeField(default=timezone.now, db_index=True)
    user_unread = models.BooleanField('Non lu par l\'utilisateur', default=False, db_index=True)
    staff_unread = models.BooleanField('À traiter par l\'équipe', default=False, db_index=True)
    is_closed = models.BooleanField('Clôturée', default=False)

    class Meta:
        ordering = ['-last_message_at']
        verbose_name = 'Conversation'
        verbose_name_plural = 'Conversations'

    def __str__(self):
        return f'{self.subject} · {self.user}'

    def get_absolute_url(self):
        return reverse('inbox:thread', args=[self.pk])


class Message(models.Model):
    thread = models.ForeignKey(Thread, on_delete=models.CASCADE, related_name='messages')
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    from_staff = models.BooleanField('Écrit par l\'équipe', default=False)
    body = models.TextField('Message', max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'pk']
        verbose_name = 'Message'

    def __str__(self):
        return self.body[:60]


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    text = models.CharField(max_length=200)
    url = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        indexes = [models.Index(fields=['user', 'read_at'])]
        verbose_name = 'Notification'

    def __str__(self):
        return self.text


class Announcement(models.Model):
    class Level(models.TextChoices):
        INFO = 'info', 'Information'
        SUCCESS = 'success', 'Bonne nouvelle'
        WARNING = 'warning', 'Attention'

    class Audience(models.TextChoices):
        ALL = 'all', 'Tout le monde'
        ANON = 'anon', 'Visiteurs non connectés'
        MEMBERS = 'members', 'Utilisateurs connectés'
        SUBSCRIBERS = 'subscribers', 'Abonnés'
        FREE = 'free', 'Utilisateurs sans abonnement'
        CONTRIBUTORS = 'contributors', 'Contributeurs'

    text = models.CharField('Texte', max_length=200)
    link_url = models.CharField('Lien (facultatif)', max_length=300, blank=True, help_text='Ex. : /anciens-sujets/ ou https://…')
    link_label = models.CharField('Texte du lien', max_length=40, blank=True)
    level = models.CharField('Style', max_length=10, choices=Level.choices, default=Level.INFO)
    audience = models.CharField('Qui le voit', max_length=14, choices=Audience.choices, default=Audience.ALL)
    starts_at = models.DateTimeField('Début', default=timezone.now)
    ends_at = models.DateTimeField('Fin (facultatif)', null=True, blank=True)
    is_active = models.BooleanField('Actif', default=True)
    hide_if_installed = models.BooleanField("Masquer pour ceux qui ont installé l'application", default=False,
                                            help_text="Utile pour une annonce « Installe l'application » : elle disparaît dès que la personne l'a installée.")
    dismissible = models.BooleanField('Peut être fermé', default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-starts_at']
        verbose_name = 'Annonce (bandeau)'
        verbose_name_plural = 'Annonces (bandeau)'

    def __str__(self):
        return self.text[:60]

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.link_url and not (self.link_url.startswith('/') and not self.link_url.startswith('//') or self.link_url.startswith('https://')):
            raise ValidationError({'link_url': 'Le lien doit commencer par / ou https://'})
