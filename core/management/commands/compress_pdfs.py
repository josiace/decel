"""Compresse les PDF déjà stockés (à lancer une fois, ou après un gros import).

  python manage.py compress_pdfs --dry-run     # montre ce qui serait fait, ne change rien
  python manage.py compress_pdfs --limit 20    # traite 20 fichiers
  python manage.py compress_pdfs               # traite tout

Sûr : l'ancien fichier n'est supprimé qu'après l'enregistrement du nouveau ; on peut relancer à volonté
(un fichier déjà compressé ne gagne plus rien et est laissé tel quel).
"""
import os

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand

from content.models import Content
from core import pdfopt


def mo(n):
    return f'{n / 1024 / 1024:.1f} Mo'


class Command(BaseCommand):
    help = 'Compresse les PDF déjà stockés.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true')
        parser.add_argument('--limit', type=int, default=0)

    def handle(self, *args, **opts):
        eng = pdfopt.engine()
        if not eng:
            self.stderr.write('Aucun moteur de compression (installe Ghostscript ou PyMuPDF : pip install pymupdf).')
            return
        self.stdout.write(f'Moteur : {eng}')
        qs = Content.objects.exclude(file='').filter(file__iendswith='.pdf').order_by('-id')
        done = before_total = after_total = 0
        for c in qs:
            if opts['limit'] and done >= opts['limit']:
                break
            try:
                with c.file.open('rb') as f:
                    data = f.read()
            except Exception as exc:
                self.stderr.write(f'#{c.pk} illisible : {exc}')
                continue
            if len(data) < pdfopt._opt('PDF_MIN_SIZE_KB', 500) * 1024:
                continue
            done += 1
            new, _e, gain = pdfopt.compress_bytes(data)
            if new is None:
                self.stdout.write(f'#{c.pk} {mo(len(data))} : inchangé')
                before_total += len(data); after_total += len(data)
                continue
            self.stdout.write(f'#{c.pk} {mo(len(data))} -> {mo(len(new))} (-{gain:.0f} %)')
            before_total += len(data); after_total += len(new)
            if opts['dry_run']:
                continue
            old_name = c.file.name
            storage = c.file.storage
            c.file.save(os.path.basename(old_name), ContentFile(new), save=True)
            if old_name != c.file.name:
                storage.delete(old_name)
        if before_total:
            self.stdout.write(self.style.SUCCESS(
                f'Total : {mo(before_total)} -> {mo(after_total)} (-{(before_total-after_total)/before_total*100:.0f} %)'
                + (' [simulation]' if opts['dry_run'] else '')))
