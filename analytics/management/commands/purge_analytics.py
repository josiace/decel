from django.core.management.base import BaseCommand

from analytics.services import RETENTION_DAYS, purge


class Command(BaseCommand):
    help = "Supprime les pages vues et recherches de plus de 6 mois (à lancer chaque semaine)."

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=RETENTION_DAYS)

    def handle(self, *args, **opts):
        a, b = purge(opts['days'])
        self.stdout.write(f'{a} pages vues et {b} recherches supprimées.')
