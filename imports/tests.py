import io
import shutil
import tempfile
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import ContributorProfile, User
from catalog.models import Country, GradeLevel, Subject
from content.models import Content
from exams.models import Exam, Question

from . import engine
from .models import ImportJob
from .samples import TEMPLATE_CSV

TMP = tempfile.mkdtemp(prefix='decel-imports-')
PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF'
HEAD = 'type,matiere,pays,niveau,examen,titre,question,a,b,c,d,correct,points,explication,notation,duree,seuil,texte,description,prix,td,fichier\n'


def mk(email, **kw):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name='A', last_name='B', **kw)


def make_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def f(text, name='i.csv', enc='utf-8'):
    return SimpleUploadedFile(name, text.encode(enc))


@override_settings(PRIVATE_MEDIA_ROOT=TMP)
class ImportBase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        self.user = mk('prof@t.ml')
        ContributorProfile.objects.create(user=self.user)
        self.subject = Subject.objects.get_or_create(name='Parasitologie')[0]
        self.grade = GradeLevel.objects.get_or_create(name='Licence 2')[0]
        self.client.force_login(self.user)

    def plan(self, text, zip_bytes=b'', defaults=None, allow=False, user=None):
        return engine.build_plan(user or self.user, text.encode(), zip_bytes, defaults or {}, allow)

    def errors(self, text, **kw):
        with self.assertRaises(engine.ImportErrors) as cm:
            self.plan(text, **kw)
        return cm.exception.errors


class EngineTests(ImportBase):
    def test_template_builds_and_applies(self):
        plan = self.plan(TEMPLATE_CSV.replace('cours-diallo.pdf', ''))
        st = plan['stats']
        self.assertEqual((st['exams'], st['questions'], st['courses'], st['tds'], st['corrections']), (1, 2, 2, 1, 1))
        engine.apply_plan(self.user, plan)
        self.assertEqual(Exam.objects.get().questions.count(), 2)
        td = Content.objects.get(kind='td')
        corr = Content.objects.get(kind='correction')
        self.assertEqual(corr.td, td)
        self.assertTrue(all(c.status == 'draft' for c in Content.objects.all()))
        self.assertEqual(Exam.objects.get().status, 'draft')

    def test_defaults_and_row_override_and_multi_subject(self):
        Subject.objects.create(name='Anatomie')
        csv = HEAD + 'cours,,,,,Cours A,,,,,,,,,,,,texte A,,0,,\ncours,anatomie,,,,Cours B,,,,,,,,,,,,texte B,,0,,\n'
        plan = self.plan(csv, defaults={'matiere': 'Parasitologie', 'niveau': 'Licence 2'})
        engine.apply_plan(self.user, plan)
        self.assertEqual(Content.objects.get(title='Cours A').subject.name, 'Parasitologie')
        self.assertEqual(Content.objects.get(title='Cours B').subject.name, 'Anatomie')   # insensible à la casse
        self.assertEqual(Content.objects.get(title='Cours B').grade_level, self.grade)

    def test_accent_insensitive_matching(self):
        Country.objects.get_or_create(name="Côte d'Ivoire", defaults={'code': 'CIV'})
        plan = self.plan(HEAD + "cours,Parasitologie,cote d'ivoire,,,C,,,,,,,,,,,,t,,0,,\n")
        self.assertEqual(plan['contents'][0]['country'].name, "Côte d'Ivoire")

    def test_exam_groups_rows_and_inherits_metadata(self):
        csv = (HEAD + 'question,Parasitologie,,Licence 2,Partiel,,Q1,x,y,,,A,1,,,20,70,,,,,\n'
               + 'question,,,,partiel,,Q2,x,y,,,B,2,,souple,,,,,,,\n')
        plan = self.plan(csv)
        (ex,) = plan['exams']
        self.assertEqual((len(ex['questions']), ex['duration'], ex['passing']), (2, 20, 70))
        engine.apply_plan(self.user, plan)
        self.assertEqual(Exam.objects.get().subject, self.subject)

    def test_new_subject_and_level_created_only_on_apply_and_listed_in_plan(self):
        plan = self.plan(HEAD + 'cours,Biochimie,,Master 9,,C,,,,,,,,,,,,t,,0,,\n')
        self.assertEqual((plan['new_subjects'], plan['new_grades']), (['Biochimie'], ['Master 9']))
        self.assertFalse(Subject.objects.filter(name='Biochimie').exists())
        engine.apply_plan(self.user, plan)
        self.assertTrue(Subject.objects.filter(name='Biochimie', created_by=self.user).exists())
        self.assertTrue(GradeLevel.objects.filter(name='Master 9').exists())

    def test_new_subject_twice_with_different_case_creates_once(self):
        plan = self.plan(HEAD + 'cours,Biochimie,,,,A,,,,,,,,,,,,t,,0,,\ncours,BIOCHIMIE,,,,B,,,,,,,,,,,,t,,0,,\n')
        engine.apply_plan(self.user, plan)
        self.assertEqual(Subject.objects.filter(name__iexact='biochimie').count(), 1)

    def test_unknown_country_refused(self):
        self.assertTrue(any('pays' in e for e in self.errors(HEAD + 'cours,Parasitologie,Atlantide,,,C,,,,,,,,,,,,t,,0,,\n')))

    def test_no_subject_anywhere_refused(self):
        self.assertTrue(any('matière' in e for e in self.errors(HEAD + 'cours,,,,,C,,,,,,,,,,,,t,,0,,\n')))

    def test_all_errors_listed_with_lines_and_nothing_written(self):
        csv = (HEAD + 'cours,Parasitologie,,,,Bon,,,,,,,,,,,,t,,0,,\n' + 'bidule,Parasitologie,,,,X,,,,,,,,,,,,t,,0,,\n'
               + 'cours,Parasitologie,,,,,,,,,,,,,,,,t,,0,,\n' + 'cours,Parasitologie,,,,P,,,,,,,,,,,,t,,abc,,\n'
               + 'corrige,Parasitologie,,,,C,,,,,,,,,,,,t,,0,,\n' + 'corrige,Parasitologie,,,,C2,,,,,,,,,,,,t,,0,TD fantôme,\n'
               + 'question,Parasitologie,,,,,Q,x,y,,,A,1,,,,,,,,,\n')
        errs = self.errors(csv)
        self.assertEqual(len(errs), 6)
        self.assertTrue(errs[0].startswith('Ligne 3'))
        self.assertEqual(Content.objects.count(), 0)

    def test_missing_type_column_and_bad_files(self):
        for raw in (b'', b'a,b\n1,2\n', b'PK\x03\x04\x00\x00', b'\xff\xfe\x00bad'):
            with self.assertRaises(engine.ImportErrors, msg=raw):
                engine.build_plan(self.user, raw)

    def test_price_and_size_limits(self):
        self.assertTrue(self.errors(HEAD + 'cours,Parasitologie,,,,C,,,,,,,,,,,,t,,-5,,\n'))
        self.assertTrue(self.errors(HEAD + 'cours,Parasitologie,,,,C,,,,,,,,,,,,t,,999999,,\n'))
        self.assertTrue(self.errors(HEAD + 'cours,Parasitologie,,,,C,,,,,,,,,,,,' + 'x' * 50_001 + ',,0,,\n'))

    def test_duplicates_refused_unless_allowed(self):
        csv = HEAD + 'cours,Parasitologie,,,,Doublon,,,,,,,,,,,,t,,0,,\n'
        engine.apply_plan(self.user, self.plan(csv))
        self.assertTrue(any('existe déjà' in e for e in self.errors(csv)))
        engine.apply_plan(self.user, self.plan(csv, allow=True))
        self.assertEqual(Content.objects.filter(title='Doublon').count(), 2)
        self.assertTrue(any("déjà dans l'import" in e for e in self.errors(csv + csv.split('\n')[1] + '\n', allow=True)))

    def test_correction_can_target_existing_td_of_same_author_only(self):
        td = Content.objects.create(kind='td', title='Vieux TD', subject=self.subject, author=self.user, body='x')
        engine.apply_plan(self.user, self.plan(HEAD + 'corrige,Parasitologie,,,,Corrigé,,,,,,,,,,,,t,,0,Vieux TD,\n'))
        self.assertEqual(Content.objects.get(kind='correction').td, td)
        other = mk('autre@t.ml')
        ContributorProfile.objects.create(user=other)
        with self.assertRaises(engine.ImportErrors):
            self.plan(HEAD + 'corrige,Parasitologie,,,,Corrigé 2,,,,,,,,,,,,t,,0,Vieux TD,\n', user=other)

    def test_permissions_per_row_type_and_catalog_creation(self):
        only_exams = mk('e@t.ml')
        ContributorProfile.objects.create(user=only_exams, can_create_courses=False)
        errs = self.errors(HEAD + 'cours,Parasitologie,,,,C,,,,,,,,,,,,t,,0,,\n', user=only_exams)
        self.assertTrue(any('droit' in e for e in errs))
        # pas le droit de créer au catalogue : contributeur sans rôle catalogue
        student = mk('s@t.ml')
        self.assertTrue(self.errors(HEAD + 'cours,Parasitologie,,,,C,,,,,,,,,,,,t,,0,,\n', user=student))

    def test_excel_cp1252_and_semicolon(self):
        txt = HEAD.replace(',', ';') + 'cours;Parasitologie;;;;Café;;;;;;;;;;;;éléphant;;0;;\n'
        plan = engine.build_plan(self.user, txt.encode('cp1252'))
        self.assertEqual(plan['contents'][0]['title'], 'Café')


class ZipTests(ImportBase):
    CSV = HEAD + 'cours,Parasitologie,,,,Cours PDF,,,,,,,,,,,,,,50,,cours.pdf\n'

    def test_pdf_attached_from_zip(self):
        plan = self.plan(self.CSV, make_zip({'cours.pdf': PDF}))
        engine.check_files(plan)
        engine.apply_plan(self.user, plan)
        c = Content.objects.get()
        self.assertEqual((c.file_type, c.price_dc, c.status), ('pdf', 50, 'draft'))
        self.assertTrue(c.file.size > 0)

    def test_subfolder_and_case_in_zip_are_tolerated(self):
        plan = self.plan(self.CSV, make_zip({'dossier/Cours.PDF': PDF}))
        engine.check_files(plan)
        engine.apply_plan(self.user, plan)
        self.assertTrue(Content.objects.get().file)

    def test_missing_file_or_missing_zip(self):
        # un PDF absent n'est plus une erreur : le contenu attend son fichier (ajout plus tard, sans ZIP)
        for plan in (self.plan(self.CSV, make_zip({'autre.pdf': PDF})), self.plan(self.CSV)):
            self.assertEqual(plan['stats']['waiting'], 1)
            engine.apply_plan(self.user, plan)
        self.assertEqual(Content.objects.filter(expected_file='cours.pdf').count(), 2)

    def test_fake_pdf_in_zip_is_refused_before_anything_is_written(self):
        plan = self.plan(self.CSV, make_zip({'cours.pdf': b'<html><script>x</script></html>'}))
        with self.assertRaises(engine.ImportErrors):
            engine.check_files(plan)
        self.assertEqual(Content.objects.count(), 0)

    def test_path_traversal_names_never_touch_disk(self):
        plan = self.plan(HEAD + 'cours,Parasitologie,,,,C,,,,,,,,,,,,,,0,,evil.pdf\n', make_zip({'../../evil.pdf': PDF}))
        engine.check_files(plan)
        engine.apply_plan(self.user, plan)
        c = Content.objects.get()
        self.assertNotIn('..', c.file.name)

    def test_corrupt_zip_and_duplicate_names_and_executables(self):
        self.assertTrue(self.errors(self.CSV, zip_bytes=b'pas un zip'))
        self.assertTrue(self.errors(self.CSV, zip_bytes=make_zip({'a/cours.pdf': PDF, 'b/cours.pdf': PDF})))
        plan = self.plan(HEAD + 'cours,Parasitologie,,,,C,,,,,,,,,,,,,,0,,run.exe\n', make_zip({'run.exe': b'MZ'}))
        with self.assertRaises(engine.ImportErrors):
            engine.check_files(plan)

    def test_too_many_members(self):
        many = make_zip({f'f{i}.pdf': PDF for i in range(engine.MAX_ZIP_MEMBERS + 1)})
        self.assertTrue(any('volumineux' in e for e in self.errors(self.CSV, zip_bytes=many)))

    def test_empty_course_is_a_shell_to_complete_and_cannot_be_published(self):
        from content import services
        plan = self.plan(HEAD + 'cours,Parasitologie,,,,Coquille,,,,,,,,,,,,,,0,,\n')
        self.assertEqual(plan['stats']['empty'], 1)
        engine.apply_plan(self.user, plan)
        with self.assertRaises(services.ContentError):
            services.publish(Content.objects.get())


class ViewTests(ImportBase):
    def test_two_step_flow(self):
        url = reverse('imports:upload')
        self.assertEqual(self.client.get(url).status_code, 200)
        r = self.client.post(url, {'csv': f(TEMPLATE_CSV.replace('cours-diallo.pdf', '')), 'matiere': '', 'pays': '', 'niveau': ''})
        self.assertContains(r, 'Voici ce qui sera créé')
        self.assertEqual(Content.objects.count(), 0)        # rien d'écrit avant confirmation
        job = ImportJob.objects.get()
        r = self.client.post(reverse('imports:confirm', args=[job.pk]))
        self.assertRedirects(r, reverse('content:todo'))
        self.assertEqual((Exam.objects.count(), Content.objects.count()), (1, 5))
        self.assertFalse(ImportJob.objects.exists())

    def test_errors_page_and_nothing_stored(self):
        r = self.client.post(reverse('imports:upload'), {'csv': f(HEAD + 'bidule,x\n')})
        self.assertContains(r, "Rien n'a été importé")
        self.assertFalse(ImportJob.objects.exists())

    def test_cancel(self):
        self.client.post(reverse('imports:upload'), {'csv': f(HEAD + 'cours,Parasitologie,,,,C,,,,,,,,,,,,t,,0,,\n')})
        job = ImportJob.objects.get()
        self.client.post(reverse('imports:cancel', args=[job.pk]))
        self.assertFalse(ImportJob.objects.exists())
        self.assertEqual(Content.objects.count(), 0)

    def test_others_cannot_confirm_my_job(self):
        self.client.post(reverse('imports:upload'), {'csv': f(HEAD + 'cours,Parasitologie,,,,C,,,,,,,,,,,,t,,0,,\n')})
        job = ImportJob.objects.get()
        other = mk('autre@t.ml')
        ContributorProfile.objects.create(user=other)
        self.client.force_login(other)
        self.assertEqual(self.client.post(reverse('imports:confirm', args=[job.pk])).status_code, 404)
        self.assertEqual(Content.objects.count(), 0)

    def test_confirm_is_not_replayable(self):
        self.client.post(reverse('imports:upload'), {'csv': f(HEAD + 'cours,Parasitologie,,,,C,,,,,,,,,,,,t,,0,,\n')})
        job = ImportJob.objects.get()
        self.client.post(reverse('imports:confirm', args=[job.pk]))
        self.assertEqual(self.client.post(reverse('imports:confirm', args=[job.pk])).status_code, 404)
        self.assertEqual(Content.objects.count(), 1)

    def test_state_changes_between_preview_and_confirm_are_rechecked(self):
        self.client.post(reverse('imports:upload'), {'csv': f(HEAD + 'cours,Parasitologie,,,,Titre,,,,,,,,,,,,t,,0,,\n')})
        job = ImportJob.objects.get()
        Content.objects.create(kind='course', title='Titre', subject=self.subject, author=self.user, body='x')
        r = self.client.post(reverse('imports:confirm', args=[job.pk]))
        self.assertContains(r, 'existe déjà')
        self.assertEqual(Content.objects.count(), 1)

    def test_students_and_anonymous_refused(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse('imports:upload')).status_code, 302)
        self.client.force_login(mk('eleve@t.ml'))
        self.assertRedirects(self.client.get(reverse('imports:upload')), reverse('accounts:accueil'))
        self.assertRedirects(self.client.get(reverse('imports:template')), reverse('accounts:accueil'))

    def test_wrong_extensions_and_html_escaped_in_preview(self):
        r = self.client.post(reverse('imports:upload'), {'csv': f('x', 'a.exe')})
        self.assertContains(r, 'pas un fichier .csv')
        r = self.client.post(reverse('imports:upload'), {'csv': f(HEAD + 'cours,Parasitologie,,,,<script>alert(1)</script>,,,,,,,,,,,,t,,0,,\n')})
        self.assertNotContains(r, '<script>alert(1)</script>')

    def test_template_download(self):
        r = self.client.get(reverse('imports:template'))
        self.assertEqual(r['Content-Type'], 'text/csv; charset=utf-8')
