import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from accounts.models import ContributorProfile, User
from catalog.models import GradeLevel, Subject, Track
from content import quick
from content.models import Content, PendingFile

PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'


class DetectTests(SimpleTestCase):
    def test_year_formats(self):
        self.assertEqual(quick.detect_year('Chimie 2023-2024.pdf'), '2023-2024')
        self.assertEqual(quick.detect_year('chimie_2023_2024_final.pdf'), '2023-2024')
        self.assertEqual(quick.detect_year('Chimie 2023-24.pdf'), '2023-2024')
        self.assertEqual(quick.detect_year('Chimie 2023-2025.pdf'), '')   # pas consécutives : on ne devine pas
        self.assertEqual(quick.detect_year('Chimie.pdf'), '')

    def test_session(self):
        self.assertEqual(quick.detect_session('Chimie 2023-2024 rattrapage.pdf'), '2')
        self.assertEqual(quick.detect_session('Chimie_2e_session.pdf'), '2')
        self.assertEqual(quick.detect_session('Chimie 1ère session.pdf'), '1')
        self.assertEqual(quick.detect_session('Chimie.pdf'), '')

    def test_clean_title(self):
        self.assertEqual(quick.clean_title('pharmaco_cours_1 (1).pdf'), 'Pharmaco cours 1')
        self.assertEqual(quick.clean_title('cours - Copie.pdf'), 'Cours')


class ChapterDetectTests(SimpleTestCase):
    def test_detect_chapter_number(self):
        self.assertEqual(quick.detect_chapter_number('Pharmaco chapitre 4 antibio.pdf'), 4)
        self.assertEqual(quick.detect_chapter_number('Pharmaco 2023.pdf'), 0)


class MatchTests(TestCase):
    def test_best_match_uses_whole_words_and_longest(self):
        a = Subject.objects.create(name='Chimie')
        b = Subject.objects.create(name='Chimie organique')
        c = Subject.objects.create(name='Bio')
        items = [a, b, c]
        self.assertEqual(quick.best_match('Chimie organique cours 2.pdf', items), b)
        self.assertEqual(quick.best_match('Chimie TD.pdf', items), a)
        self.assertIsNone(quick.best_match('Biologie cellulaire.pdf', items))   # « Bio » n'est pas un mot entier
        self.assertIsNone(quick.best_match('Autre chose.pdf', items))


class QuickFlowTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.u = User.objects.create_user(email='c@t.ml', password='Secret-pass-123', first_name='C', last_name='D')
        ContributorProfile.objects.create(user=self.u)
        self.u.refresh_from_db()
        track = Track.objects.create(name='Médecine')
        self.g3 = GradeLevel.objects.create(name='3e année', track=track)
        self.chim = Subject.objects.create(name='Chimie')
        self.pharma = Subject.objects.create(name='Pharmacologie')
        self.client.force_login(self.u)
        self.addCleanup(self.cleanup_files)

    def cleanup_files(self):
        for p in PendingFile.objects.all():
            p.delete_with_file()
        for c in Content.objects.exclude(file=''):
            c.file.delete(save=False)

    def drop(self, names, kind='cours', **extra):
        files = [SimpleUploadedFile(n, PDF, content_type='application/pdf') for n in names]
        return self.client.post(reverse('content:quick'), {'type': kind, 'price': '0', 'files': files, **extra})

    def test_pages_need_contributor(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse('content:quick')).status_code, 302)

    def test_upload_page_renders(self):
        r = self.client.get(reverse('content:quick'))
        self.assertContains(r, 'Dépôt rapide')

    def test_courses_flow_guesses_subject_and_creates_drafts(self):
        r = self.drop(['Chimie 3e année cours 1.pdf', 'Pharmacologie cours 2.pdf', 'inconnu.pdf'])
        self.assertEqual(r.status_code, 302)
        review = self.client.get(r['Location'])
        self.assertContains(review, 'Matière reconnue')
        self.assertContains(review, 'À classer')            # « inconnu.pdf »
        batch = PendingFile.objects.first().batch
        rows = {p.name: p.pk for p in PendingFile.objects.filter(batch=batch)}
        post = {'type': 'cours', 'price': '15'}
        for name, pk in rows.items():
            post[f'title_{pk}'] = quick.clean_title(name)
            post[f'subject_{pk}'] = {'Chimie 3e année cours 1.pdf': self.chim.pk, 'Pharmacologie cours 2.pdf': self.pharma.pk}.get(name, '')
            post[f'grade_{pk}'] = self.g3.pk
        r = self.client.post(reverse('content:quick_review', args=[batch]), post)
        # 2 créés, 1 refusé (matière manquante) : on reste sur le tableau avec le fichier restant
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'inconnu.pdf')
        self.assertEqual(Content.objects.filter(author=self.u).count(), 2)
        c = Content.objects.get(subject=self.chim)
        self.assertEqual((c.kind, c.status, c.price_dc, c.grade_level_id), ('course', 'draft', 15, self.g3.pk))
        self.assertTrue(c.file)
        self.assertEqual(PendingFile.objects.filter(batch=batch).count(), 1)

    def test_skip_deletes_pending_without_creating(self):
        self.drop(['Chimie.pdf'])
        p = PendingFile.objects.get()
        r = self.client.post(reverse('content:quick_review', args=[p.batch]),
                             {'type': 'cours', f'skip_{p.pk}': '1', f'subject_{p.pk}': self.chim.pk})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Content.objects.count(), 0)
        self.assertEqual(PendingFile.objects.count(), 0)

    def test_past_papers_detect_year_and_session_and_auto_title(self):
        r = self.drop(['Chimie 2023-2024 rattrapage.pdf'], kind='ancien-sujet')
        review = self.client.get(r['Location'])
        self.assertContains(review, 'value="2023-2024"')
        p = PendingFile.objects.get()
        r = self.client.post(reverse('content:quick_review', args=[p.batch]), {
            'type': 'ancien-sujet', f'title_{p.pk}': '', f'subject_{p.pk}': self.chim.pk, f'grade_{p.pk}': self.g3.pk,
            f'year_{p.pk}': '2023-2024', f'session_{p.pk}': '2'})
        self.assertEqual(r.status_code, 302)
        c = Content.objects.get()
        self.assertEqual((c.kind, c.price_dc, c.academic_year, c.session), ('past_paper', 0, '2023-2024', '2'))
        self.assertIn('2023-2024', c.title)

    def test_summary_requires_course_and_autolinks_by_title(self):
        course = Content.objects.create(kind='course', title='Cours de chimie', subject=self.chim, author=self.u, grade_level=self.g3)
        r = self.drop(['Résumé Cours de chimie.pdf'], kind='resume')
        review = self.client.get(r['Location'])
        self.assertContains(review, f'value="{course.pk}" selected')
        p = PendingFile.objects.get()
        bad = self.client.post(reverse('content:quick_review', args=[p.batch]), {
            'type': 'resume', f'title_{p.pk}': 'Résumé', f'subject_{p.pk}': self.chim.pk, f'course_{p.pk}': ''})
        self.assertEqual(bad.status_code, 200)       # cours obligatoire : rien créé
        self.assertEqual(Content.objects.filter(kind='summary').count(), 0)
        ok = self.client.post(reverse('content:quick_review', args=[p.batch]), {
            'type': 'resume', f'title_{p.pk}': 'Résumé', f'subject_{p.pk}': self.chim.pk, f'course_{p.pk}': course.pk})
        self.assertEqual(ok.status_code, 302)
        self.assertEqual(Content.objects.get(kind='summary').course_id, course.pk)

    def test_cannot_use_someone_elses_batch(self):
        self.drop(['Chimie.pdf'])
        batch = PendingFile.objects.get().batch
        other = User.objects.create_user(email='o@t.ml', password='Secret-pass-123', first_name='O', last_name='P')
        ContributorProfile.objects.create(user=other)
        self.client.force_login(other)
        r = self.client.get(reverse('content:quick_review', args=[batch]))
        self.assertEqual(r.status_code, 302)          # lot introuvable pour lui

    def test_refuses_bad_file_and_too_many(self):
        r = self.client.post(reverse('content:quick'), {'type': 'cours', 'files': [SimpleUploadedFile('faux.pdf', b'pas un pdf')]})
        self.assertContains(r, "pas un vrai PDF")
        r = self.drop([f'f{i}.pdf' for i in range(quick.MAX_BATCH_FILES + 1)])
        self.assertContains(r, 'Trop de fichiers')

    def test_cancel(self):
        self.drop(['Chimie.pdf'])
        p = PendingFile.objects.get()
        self.client.post(reverse('content:quick_cancel', args=[p.batch]))
        self.assertEqual(PendingFile.objects.count(), 0)
