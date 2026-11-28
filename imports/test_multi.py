from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from catalog.models import GradeLevel, Track
from content.models import Content
from exams.models import Exam

from . import engine
from .models import ImportJob
from .tests import PDF, ImportBase

H = 'type,matiere,filiere,niveau,examen,titre,question,a,b,correct,td,cours,fichier\n'


class FiliereTests(ImportBase):
    def test_filiere_and_year_created_after_confirmation_and_linked(self):
        plan = self.plan(H + 'cours,Parasitologie,Médecine,3e année,,Cours A,,,,,,,\n')
        self.assertEqual(plan['new_tracks'], ['Médecine'])
        self.assertEqual(plan['new_grades'], ['Médecine — 3e année'])
        engine.apply_plan(self.user, plan)
        g = Content.objects.get().grade_level
        self.assertEqual((g.name, g.track.name), ('3e année', 'Médecine'))

    def test_same_year_name_in_two_tracks_needs_filiere(self):
        for t in ('Médecine', 'Pharmacie'):
            GradeLevel.objects.create(name='3e année', track=Track.objects.get_or_create(name=t)[0])
        errs = self.errors(H + 'cours,Parasitologie,,3e année,,Cours A,,,,,,,\n')
        self.assertTrue(any('plusieurs filières' in e for e in errs))
        engine.apply_plan(self.user, self.plan(H + 'cours,Parasitologie,pharmacie,3E ANNEE,,Cours A,,,,,,,\n'))
        self.assertEqual(Content.objects.get().grade_level.track.name, 'Pharmacie')


class SummaryImportTests(ImportBase):
    def test_summary_row_links_to_course(self):
        csv = H + 'cours,Parasitologie,,,,Cours P,,,,,,,\n' + 'resume,Parasitologie,,,,Résumé P,,,,,,Cours P,\n'
        engine.apply_plan(self.user, self.plan(csv))
        r = Content.objects.get(kind='summary')
        self.assertEqual(r.course.title, 'Cours P')

    def test_summary_without_course_refused(self):
        errs = self.errors(H + 'resume,Parasitologie,,,,Résumé seul,,,,,,,\n')
        self.assertTrue(any('résumé doit indiquer' in e for e in errs))


class MultiCsvTests(ImportBase):
    def test_two_files_merge_and_errors_name_the_file(self):
        a = ('a.csv', (H + 'cours,Parasitologie,,,,Cours A,,,,,,,\n').encode())
        b = ('b.csv', (H + 'td,Parasitologie,,,,TD B,,,,,,Cours A,\n').encode())
        plan = engine.build_plan(self.user, [a, b], b'', {}, False)
        engine.apply_plan(self.user, plan)
        self.assertEqual(Content.objects.get(kind='td').course.title, 'Cours A')  # lien entre deux fichiers
        bad = ('c.csv', (H + 'corrige,Parasitologie,,,,Corr,,,,,,,\n').encode())
        with self.assertRaises(engine.ImportErrors) as cm:
            engine.build_plan(self.user, [a, bad], b'', {}, True)
        self.assertTrue(any(e.startswith('c.csv, ligne 2') for e in cm.exception.errors), cm.exception.errors)

    def test_pack_roundtrip_and_limit(self):
        files = [('x.csv', b'1'), ('y.csv', b'2')]
        self.assertEqual(engine.unpack_csvs(engine.pack_csvs(files)), files)
        with self.assertRaises(engine.ImportErrors):
            engine.build_plan(self.user, [(f'{i}.csv', b'type\n') for i in range(engine.MAX_CSV_FILES + 1)], b'', {}, False)

    def test_view_flow_with_two_csv_files(self):
        f1 = SimpleUploadedFile('a.csv', (H + 'cours,Parasitologie,,,,Cours A,,,,,t,,\n').encode())
        f2 = SimpleUploadedFile('b.csv', (H + 'td,Parasitologie,,,,TD B,,,,,t,Cours A,\n').encode())
        r = self.client.post(reverse('imports:upload'), {'csv': [f1, f2]})
        self.assertEqual(r.status_code, 200)
        job = ImportJob.objects.get()
        self.assertTrue(job.multi)
        r = self.client.post(reverse('imports:confirm', args=[job.pk]))
        self.assertEqual(Content.objects.count(), 2)
        self.assertEqual(ImportJob.objects.count(), 0)

    def test_file_expected_is_remembered_without_zip(self):
        engine.apply_plan(self.user, self.plan(H + 'cours,Parasitologie,,,,Cours A,,,,,,,cours-a.pdf\n'))
        c = Content.objects.get()
        self.assertEqual((c.expected_file, bool(c.file)), ('cours-a.pdf', False))
