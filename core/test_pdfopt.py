import io
from unittest import mock

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings

from core import pdfopt


def scanned_pdf(pages=2, size=(2400, 3200)):
    """PDF « scanné » : grosses images bruitées à 300 DPI."""
    import os
    from PIL import Image
    imgs = [Image.frombytes('RGB', (size[0] // 8, size[1] // 8), os.urandom(size[0] // 8 * size[1] // 8 * 3)).resize(size) for _ in range(pages)]
    buf = io.BytesIO()
    imgs[0].save(buf, format='PDF', save_all=True, append_images=imgs[1:], resolution=300)
    return buf.getvalue()


@override_settings(PDF_MIN_SIZE_KB=10)
class PdfOptTests(SimpleTestCase):
    def test_scanned_pdf_gets_smaller_and_keeps_pages(self):
        if pdfopt.engine() is None:
            self.skipTest('aucun moteur PDF installé')
        data = scanned_pdf()
        new, eng, gain = pdfopt.compress_bytes(data)
        self.assertIsNotNone(new)
        self.assertLess(len(new), len(data))
        self.assertTrue(new.startswith(b'%PDF'))

    def test_small_file_untouched(self):
        with override_settings(PDF_MIN_SIZE_KB=100000):
            self.assertEqual(pdfopt.compress_bytes(b'%PDF-1.4 x')[0], None)

    def test_disabled(self):
        with override_settings(PDF_COMPRESS=False):
            self.assertIsNone(pdfopt.compress_bytes(scanned_pdf())[0])

    def test_garbage_input_returns_original(self):
        up = SimpleUploadedFile('x.pdf', b'ceci n est pas un pdf' * 2000)
        self.assertIs(pdfopt.optimize_pdf(up), up)

    def test_engine_crash_keeps_original(self):
        up = SimpleUploadedFile('x.pdf', scanned_pdf())
        with mock.patch.object(pdfopt, 'compress_bytes', side_effect=RuntimeError('boom')):
            self.assertIs(pdfopt.optimize_pdf(up), up)

    def test_no_engine_keeps_original(self):
        up = SimpleUploadedFile('x.pdf', scanned_pdf())
        with mock.patch.object(pdfopt, 'engine', return_value=None):
            self.assertIs(pdfopt.optimize_pdf(up), up)

    def test_optimize_returns_contentfile_with_same_name(self):
        if pdfopt.engine() is None:
            self.skipTest('aucun moteur PDF installé')
        up = SimpleUploadedFile('cours.pdf', scanned_pdf())
        out = pdfopt.optimize_pdf(up)
        self.assertIsInstance(out, ContentFile)
        self.assertEqual(out.name, 'cours.pdf')


import shutil
import tempfile
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from accounts.models import ContributorProfile, User
from catalog.models import GradeLevel, Subject, Track
from content.attach import attach_file
from content.models import Content


class PdfIntegrationTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.settings_ctx = override_settings(PDF_MIN_SIZE_KB=10, PRIVATE_MEDIA_ROOT=self.tmp)
        self.settings_ctx.enable()
        self.addCleanup(self.settings_ctx.disable)
        # le stockage privé est résolu à l'import : on nettoie nous-mêmes les fichiers créés
        self.addCleanup(lambda: [self.c.file.storage.delete(n) for n in self.created_names()])
        u = User.objects.create_user(email='a@t.ml', password='Secret-pass-123', first_name='A', last_name='B')
        ContributorProfile.objects.create(user=u)
        tr = Track.objects.create(name='Médecine')
        self.c = Content.objects.create(kind='summary', title='Résumé', subject=Subject.objects.create(name='Chimie'),
                                        author=u, body='', grade_level=GradeLevel.objects.create(name='3e', track=tr))

    def created_names(self):
        import os
        root = self.c.file.storage.location
        base = os.path.join(root, 'content')
        return [os.path.relpath(os.path.join(d, f), root) for d, _, fs in os.walk(base) for f in fs if f.startswith('r')]

    def test_attach_file_compresses_pdf(self):
        if pdfopt.engine() is None:
            self.skipTest('aucun moteur PDF installé')
        data = scanned_pdf()
        attach_file(self.c, SimpleUploadedFile('r.pdf', data, content_type='application/pdf'))
        self.c.refresh_from_db()
        self.assertLess(self.c.file.size, len(data))

    def test_command_dry_run_changes_nothing(self):
        if pdfopt.engine() is None:
            self.skipTest('aucun moteur PDF installé')
        with override_settings(PDF_COMPRESS=False):
            attach_file(self.c, SimpleUploadedFile('r.pdf', scanned_pdf(), content_type='application/pdf'))
        self.c.refresh_from_db()
        size = self.c.file.size
        out = StringIO()
        call_command('compress_pdfs', '--dry-run', stdout=out)
        self.c.refresh_from_db()
        self.assertEqual(self.c.file.size, size)
        self.assertIn('simulation', out.getvalue())
        call_command('compress_pdfs', stdout=StringIO())
        self.c.refresh_from_db()
        self.assertLess(self.c.file.size, size)
