"""Nettoyage hebdomadaire : garde la base gratuite (500 Mo) loin de sa limite.

  python manage.py maintenance

Ce qu'il fait (rien d'important n'est supprimé) :
  - sessions de connexion expirées (clearsessions) : elles s'accumulent sinon indéfiniment ;
  - pages vues et recherches de plus de 6 mois (statistiques) ;
  - notifications déjà lues depuis plus de 90 jours.
À lancer une fois par semaine (tâche planifiée Render « Cron Job », ou à la main).
"""
from datetime import timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from analytics.services import purge
from inbox.models import Notification


class Command(BaseCommand):
    help = 'Nettoyage hebdomadaire de la base (sessions, statistiques anciennes, notifications lues).'

    def handle(self, *args, **opts):
        call_command('clearsessions')
        self.stdout.write('Sessions expirées supprimées.')
        views, searches = purge()
        self.stdout.write(f'{views} pages vues et {searches} recherches supprimées (> 6 mois).')
        cutoff = timezone.now() - timedelta(days=90)
        n = Notification.objects.filter(read_at__isnull=False, read_at__lt=cutoff).delete()[0]
        self.stdout.write(f'{n} notifications lues depuis plus de 90 jours supprimées.')
