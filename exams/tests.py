from django.test import SimpleTestCase

from .scoring import INHERIT, SOFT, STRICT, effective_mode, score_question


class ScoringTests(SimpleTestCase):
    C = {1, 3, 5}  # bonnes réponses

    def test_exact_answer_gets_full_points_in_both_modes(self):
        for mode in (STRICT, SOFT):
            self.assertEqual(score_question({1, 3, 5}, self.C, 3, mode), 6)

    def test_strict_is_all_or_nothing(self):
        for sel in ({1, 3}, {1}, {1, 3, 5, 2}, {2}, set(), {1, 2}):
            self.assertEqual(score_question(sel, self.C, 3, STRICT), 0, sel)

    def test_soft_gives_half_for_partial_without_wrong(self):
        self.assertEqual(score_question({1, 3}, self.C, 3, SOFT), 3)
        self.assertEqual(score_question({5}, self.C, 3, SOFT), 3)

    def test_soft_zero_when_any_wrong_or_empty(self):
        for sel in ({1, 2}, {1, 3, 5, 2}, {2}, set()):
            self.assertEqual(score_question(sel, self.C, 3, SOFT), 0, sel)

    def test_half_points_are_exact_integers_even_for_odd_points(self):
        self.assertEqual(score_question({1}, self.C, 1, SOFT), 1)   # 0,5 point = 1 demi-point
        self.assertEqual(score_question({1, 3, 5}, self.C, 1, SOFT), 2)

    def test_single_answer_question_cannot_be_partial(self):
        self.assertEqual(score_question({2}, {1}, 2, SOFT), 0)
        self.assertEqual(score_question({1}, {1}, 2, SOFT), 4)

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            score_question({1}, set(), 1, STRICT)
        with self.assertRaises(ValueError):
            score_question({1}, {1}, 1.5, STRICT)
        with self.assertRaises(ValueError):
            score_question({1}, {1}, True, STRICT)
        with self.assertRaises(ValueError):
            score_question({1}, {1}, 1, 'autre')

    def test_effective_mode_priority(self):
        self.assertEqual(effective_mode(SOFT, STRICT), SOFT)
        self.assertEqual(effective_mode(STRICT, SOFT), STRICT)
        self.assertEqual(effective_mode(INHERIT, SOFT), SOFT)
        self.assertEqual(effective_mode('', STRICT), STRICT)
        self.assertEqual(effective_mode(INHERIT, 'n_importe_quoi'), STRICT)


# ---------------------------------------------------------------- services
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from catalog.models import Subject

from . import services
from .models import Attempt, AttemptAnswer, Choice, Exam, ExamSettings, Question


def mk(email):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name='A', last_name='B')


class ExamBase(TestCase):
    def setUp(self):
        self.subject = Subject.objects.create(name='Anatomie')
        self.author, self.student = mk('prof@t.ml'), mk('eleve@t.ml')
        self.exam = Exam.objects.create(title='Partiel', subject=self.subject, author=self.author, status='published')
        self.q1 = self.question('Q1', [('A', True), ('B', False), ('C', True)], points=2)
        self.q2 = self.question('Q2', [('X', False), ('Y', True)], points=1)

    def question(self, text, choices, points=1, mode='inherit'):
        q = Question.objects.create(exam=self.exam, text=text, points=points, grading_mode=mode,
                                    position=self.exam.questions.count())
        for i, (t, ok) in enumerate(choices):
            Choice.objects.create(question=q, text=t, is_correct=ok, position=i)
        return q

    def ids(self, q, *texts):
        return [c.pk for c in q.choices.all() if c.text in texts]


class AttemptFlowTests(ExamBase):
    def test_start_resumes_open_attempt(self):
        a, created = services.start_attempt(self.student, self.exam)
        b, created2 = services.start_attempt(self.student, self.exam)
        self.assertEqual((created, created2, a.pk), (True, False, b.pk))

    def test_database_forbids_two_open_attempts(self):
        Attempt.objects.create(user=self.student, exam=self.exam)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Attempt.objects.create(user=self.student, exam=self.exam)

    def test_cannot_start_draft_or_empty_exam(self):
        self.exam.status = 'draft'
        self.exam.save()
        with self.assertRaises(services.ExamError):
            services.start_attempt(self.student, self.exam)
        empty = Exam.objects.create(title='Vide', subject=self.subject, author=self.author, status='published')
        with self.assertRaises(services.ExamError):
            services.start_attempt(self.student, empty)

    def test_autosave_overwrites_and_validates(self):
        a, _ = services.start_attempt(self.student, self.exam)
        services.save_answer(a, self.q1.pk, self.ids(self.q1, 'A'))
        services.save_answer(a, self.q1.pk, self.ids(self.q1, 'A', 'C'))
        self.assertEqual(AttemptAnswer.objects.get(attempt=a, question=self.q1).selected, self.ids(self.q1, 'A', 'C'))
        other = self.ids(self.q2, 'Y')
        for bad in (other, [999999], 'A', [True], [1.5], None):
            with self.assertRaises(services.ExamError, msg=repr(bad)):
                services.save_answer(a, self.q1.pk, bad)
        with self.assertRaises(services.ExamError):
            services.save_answer(a, 999999, [])

    def test_timer_blocks_saving_after_deadline(self):
        self.exam.duration_minutes = 10
        self.exam.save()
        a, _ = services.start_attempt(self.student, self.exam)
        Attempt.objects.filter(pk=a.pk).update(started_at=timezone.now() - timedelta(minutes=11))
        a.refresh_from_db()
        self.assertTrue(services.is_expired(a))
        with self.assertRaises(services.ExamError):
            services.save_answer(a, self.q1.pk, self.ids(self.q1, 'A'))

    def test_submit_scores_strict_and_freezes(self):
        a, _ = services.start_attempt(self.student, self.exam)
        services.save_answer(a, self.q1.pk, self.ids(self.q1, 'A'))      # partiel : 0 en strict
        services.save_answer(a, self.q2.pk, self.ids(self.q2, 'Y'))      # juste : 1 pt = 2 demi-points
        a = services.submit(a)
        self.assertEqual((a.score_half, a.max_half, a.percent), (2, 6, 33))
        self.assertFalse(a.passed)
        again = services.submit(a)
        self.assertEqual(again.score_half, 2)
        with self.assertRaises(services.ExamError):
            services.save_answer(a, self.q1.pk, self.ids(self.q1, 'A', 'C'))

    def test_unanswered_questions_score_zero_and_are_recorded(self):
        a, _ = services.start_attempt(self.student, self.exam)
        a = services.submit(a)
        self.assertEqual((a.score_half, a.max_half), (0, 6))
        self.assertEqual(a.answers.count(), 2)

    def test_global_soft_mode_and_question_override(self):
        s = ExamSettings.load()
        s.grading_mode = 'soft'
        s.save()
        self.q2.grading_mode = 'strict'
        self.q2.save()
        a, _ = services.start_attempt(self.student, self.exam)
        services.save_answer(a, self.q1.pk, self.ids(self.q1, 'A'))   # souple global : moitié de 2 pts = 2 demi
        a = services.submit(a)
        self.assertEqual(a.score_half, 2)
        self.assertEqual(a.answers.get(question=self.q1).mode_used, 'soft')
        self.assertEqual(a.answers.get(question=self.q2).mode_used, 'strict')

    def test_changing_mode_later_never_changes_past_results(self):
        a, _ = services.start_attempt(self.student, self.exam)
        services.save_answer(a, self.q1.pk, self.ids(self.q1, 'A'))
        a = services.submit(a)
        before = a.score_half
        s = ExamSettings.load()
        s.grading_mode = 'soft'
        s.save()
        services.regrade_exam(self.exam)
        a.refresh_from_db()
        self.assertEqual(a.score_half, before)

    def test_editing_exam_after_submit_keeps_correction_frozen_until_regrade(self):
        a, _ = services.start_attempt(self.student, self.exam)
        services.save_answer(a, self.q2.pk, self.ids(self.q2, 'X'))   # faux
        a = services.submit(a)
        self.assertEqual(a.score_half, 0)
        # l'auteur s'était trompé : X est en réalité la bonne réponse
        Choice.objects.filter(question=self.q2, text='X').update(is_correct=True)
        Choice.objects.filter(question=self.q2, text='Y').update(is_correct=False)
        a.refresh_from_db()
        self.assertEqual(a.score_half, 0)                              # figé tant qu'on ne recalcule pas
        self.assertEqual(services.regrade_exam(self.exam), 1)
        a.refresh_from_db()
        self.assertEqual(a.score_half, 2)

    def test_score_never_exceeds_max_in_database(self):
        a = Attempt.objects.create(user=self.student, exam=self.exam)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Attempt.objects.filter(pk=a.pk).update(score_half=5, max_half=2)

    def test_pass_decision_is_exact_not_rounded(self):
        a, _ = services.start_attempt(self.student, self.exam)
        services.save_answer(a, self.q1.pk, self.ids(self.q1, 'A', 'C'))   # 4/6 = 66,67 %
        a = services.submit(a)
        self.assertEqual(a.percent, 67)                                    # affichage arrondi
        a.exam.passing_percent = 67
        self.assertFalse(a.passed)                                         # mais 66,67 < 67
        a.exam.passing_percent = 66
        self.assertTrue(a.passed)

    def test_passed_uses_exam_threshold(self):
        a, _ = services.start_attempt(self.student, self.exam)
        services.save_answer(a, self.q1.pk, self.ids(self.q1, 'A', 'C'))
        services.save_answer(a, self.q2.pk, self.ids(self.q2, 'Y'))
        a = services.submit(a)
        self.assertEqual(a.percent, 100)
        self.assertTrue(a.passed)


class PublishTests(ExamBase):
    def test_publish_validation(self):
        self.exam.status = 'draft'
        self.exam.save()
        bad = self.question('Q3', [('Seule', True)])
        with self.assertRaises(services.ExamError):
            services.publish(self.exam)
        bad.choices.create(text='Autre', is_correct=False)
        services.publish(self.exam)
        self.assertEqual(self.exam.status, 'published')
        self.assertIsNotNone(self.exam.published_at)

    def test_question_without_correct_answer_or_all_correct_blocks(self):
        self.exam.status = 'draft'
        self.exam.save()
        self.question('Q3', [('a', False), ('b', False)])
        self.assertTrue(any('bonne réponse' in p for p in services.validate_exam(self.exam)))
        self.exam.questions.last().delete()
        self.question('Q4', [('a', True), ('b', True)])
        self.assertTrue(any('toutes' in p for p in services.validate_exam(self.exam)))

    def test_settings_is_a_singleton(self):
        ExamSettings.load()
        ExamSettings(grading_mode='soft').save()
        self.assertEqual(ExamSettings.objects.count(), 1)
        ExamSettings.load().delete()
        self.assertEqual(ExamSettings.objects.count(), 1)


# ---------------------------------------------------------------- vues
import json
import shutil
import tempfile
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import ContributorProfile

TMP = tempfile.mkdtemp(prefix='decel-exams-')


def png():
    buf = BytesIO()
    Image.new('RGB', (30, 30), 'blue').save(buf, 'PNG')
    return buf.getvalue()


@override_settings(PRIVATE_MEDIA_ROOT=TMP)
class ViewTests(ExamBase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        super().setUp()
        ContributorProfile.objects.create(user=self.author)

    def post_json(self, url, data):
        return self.client.post(url, json.dumps(data), content_type='application/json')

    def test_full_student_flow(self):
        self.client.force_login(self.student)
        r = self.client.post(reverse('exams:start', args=[self.exam.pk]))
        a = Attempt.objects.get()
        self.assertRedirects(r, reverse('exams:take', args=[a.pk]))
        self.assertContains(self.client.get(reverse('exams:take', args=[a.pk])), 'Remettre')
        r = self.post_json(reverse('exams:autosave', args=[a.pk]), {'question': self.q2.pk, 'choices': self.ids(self.q2, 'Y')})
        self.assertEqual(r.json(), {'ok': True})
        # la remise envoie l'état exact du formulaire : q1 = A+C ; q2 non présent dans q<id> => vide
        r = self.client.post(reverse('exams:submit', args=[a.pk]), {
            'q_present': [self.q1.pk, self.q2.pk], f'q{self.q1.pk}': self.ids(self.q1, 'A', 'C')})
        self.assertRedirects(r, reverse('exams:result', args=[a.pk]))
        a.refresh_from_db()
        self.assertEqual((a.score_half, a.max_half), (4, 6))  # q1 juste (2 pts = 4 demi), q2 vidée => 0
        html = self.client.get(reverse('exams:result', args=[a.pk])).content.decode()
        self.assertIn('67 %', html)

    def test_autosave_errors(self):
        self.client.force_login(self.student)
        a, _ = services.start_attempt(self.student, self.exam)
        url = reverse('exams:autosave', args=[a.pk])
        self.assertEqual(self.client.post(url, 'pas du json', content_type='application/json').status_code, 400)
        self.assertEqual(self.post_json(url, {'question': self.q1.pk, 'choices': [999999]}).status_code, 409)
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_other_user_cannot_touch_my_attempt(self):
        a, _ = services.start_attempt(self.student, self.exam)
        self.client.force_login(mk('intrus@t.ml'))
        for name in ('take', 'autosave', 'submit', 'result'):
            r = self.client.post(reverse(f'exams:{name}', args=[a.pk])) if name in ('autosave', 'submit') \
                else self.client.get(reverse(f'exams:{name}', args=[a.pk]))
            self.assertEqual(r.status_code, 404, name)
        a.refresh_from_db()
        self.assertEqual(a.status, 'in_progress')

    def test_result_hidden_until_submitted(self):
        a, _ = services.start_attempt(self.student, self.exam)
        self.client.force_login(self.student)
        self.assertRedirects(self.client.get(reverse('exams:result', args=[a.pk])), reverse('exams:take', args=[a.pk]))

    def test_expired_attempt_is_submitted_when_opened(self):
        self.exam.duration_minutes = 5
        self.exam.save()
        a, _ = services.start_attempt(self.student, self.exam)
        Attempt.objects.filter(pk=a.pk).update(started_at=timezone.now() - timedelta(minutes=9))
        self.client.force_login(self.student)
        self.assertRedirects(self.client.get(reverse('exams:take', args=[a.pk])), reverse('exams:result', args=[a.pk]))
        a.refresh_from_db()
        self.assertEqual(a.status, 'submitted')

    def test_draft_exam_hidden_and_listing_only_published(self):
        draft = Exam.objects.create(title='Secret', subject=self.subject, author=self.author, status='draft')
        self.assertEqual(self.client.get(draft.get_absolute_url()).status_code, 404)
        self.assertNotContains(self.client.get(reverse('exams:list')), 'Secret')
        self.assertContains(self.client.get(reverse('exams:list')), 'Partiel')

    def test_slug_redirect_and_structured_data(self):
        r = self.client.get(reverse('exams:detail', args=[self.exam.pk, 'faux']))
        self.assertRedirects(r, self.exam.get_absolute_url(), status_code=301)
        self.assertContains(self.client.get(self.exam.get_absolute_url()), 'Quiz')

    def test_my_errors_shows_only_latest_wrong_answers(self):
        self.client.force_login(self.student)
        a, _ = services.start_attempt(self.student, self.exam)
        services.save_answer(a, self.q2.pk, self.ids(self.q2, 'X'))
        services.submit(a)
        self.assertEqual(self.client.get(reverse('exams:errors')).context['total'], 2)  # Q1 vide + Q2 fausse
        b, _ = services.start_attempt(self.student, self.exam)
        services.save_answer(b, self.q1.pk, self.ids(self.q1, 'A', 'C'))
        services.save_answer(b, self.q2.pk, self.ids(self.q2, 'Y'))
        services.submit(b)
        self.assertEqual(self.client.get(reverse('exams:errors')).context['total'], 0)

    def test_answers_are_not_leaked_before_submission(self):
        self.client.force_login(self.student)
        a, _ = services.start_attempt(self.student, self.exam)
        html = self.client.get(reverse('exams:take', args=[a.pk])).content.decode()
        self.assertNotIn('is_correct', html)
        self.assertNotIn('à cocher', html)
        self.assertNotIn('Explication', html)

    def test_xss_in_texts_is_escaped(self):
        self.q1.text = '<script>alert(1)</script>'
        self.q1.explanation = '<img src=x onerror=alert(1)>'
        self.q1.save()
        self.client.force_login(self.student)
        a, _ = services.start_attempt(self.student, self.exam)
        html = self.client.get(reverse('exams:take', args=[a.pk])).content.decode()
        self.assertNotIn('<script>alert(1)</script>', html)
        services.submit(a)
        html = self.client.get(reverse('exams:result', args=[a.pk])).content.decode()
        self.assertNotIn('<img src=x', html)

    # --- espace contributeur
    def form_data(self, **extra):
        data = {'text': 'Nouvelle question', 'points': 2, 'grading_mode': 'inherit', 'explanation': 'Parce que.',
                'choice_text_0': 'Oui', 'choice_ok_0': 'on', 'choice_text_1': 'Non', 'choice_text_2': ''}
        data.update(extra)
        return data

    def test_contributor_creates_exam_and_question_with_photo_then_publishes(self):
        self.client.force_login(self.author)
        r = self.client.post(reverse('exams:create'), {'title': 'Mon examen', 'subject': self.subject.pk,
                                                       'duration_minutes': 30, 'passing_percent': 50})
        exam = Exam.objects.get(title='Mon examen')
        self.assertRedirects(r, reverse('exams:edit', args=[exam.pk]))
        self.assertEqual(exam.status, 'draft')
        # publier un examen vide est refusé
        self.client.post(reverse('exams:action', args=[exam.pk]), {'action': 'publish'})
        exam.refresh_from_db()
        self.assertEqual(exam.status, 'draft')
        photo = SimpleUploadedFile('p.png', png(), content_type='image/png')
        self.client.post(reverse('exams:question_new', args=[exam.pk]), self.form_data(image=photo))
        q = exam.questions.get()
        self.assertTrue(q.image)
        self.assertEqual([(c.text, c.is_correct) for c in q.choices.all()], [('Oui', True), ('Non', False)])
        self.client.post(reverse('exams:action', args=[exam.pk]), {'action': 'publish'})
        exam.refresh_from_db()
        self.assertEqual(exam.status, 'pending')   # contributeur non « de confiance » : l'équipe valide
        from core import moderation
        moderation.approve(exam)
        exam.refresh_from_db()
        self.assertEqual(exam.status, 'published')
        # la photo est servie aux connectés, pas aux anonymes
        self.client.logout()
        self.assertEqual(self.client.get(reverse('exams:image', args=[q.pk])).status_code, 302)
        self.client.force_login(self.student)
        r = self.client.get(reverse('exams:image', args=[q.pk]))
        self.assertEqual((r.status_code, r['Content-Type'].split('/')[0]), (200, 'image'))

    def test_question_form_validation(self):
        self.client.force_login(self.author)
        url = reverse('exams:question_new', args=[self.exam.pk])
        before = self.exam.questions.count()
        bad = [self.form_data(choice_ok_0=''),                      # aucune bonne réponse
               self.form_data(choice_text_1=''),                    # une seule proposition
               self.form_data(choice_ok_1='on'),                    # tout est juste
               self.form_data(points=0), self.form_data(points=99), self.form_data(text='')]
        for d in bad:
            if d.get('choice_ok_0') == '':
                d.pop('choice_ok_0')
            self.client.post(url, d)
        self.assertEqual(self.exam.questions.count(), before)

    def test_fake_image_refused(self):
        self.client.force_login(self.author)
        fake = SimpleUploadedFile('p.png', b'ce nest pas une image', content_type='image/png')
        self.client.post(reverse('exams:question_new', args=[self.exam.pk]), self.form_data(image=fake))
        self.assertEqual(self.exam.questions.count(), 2)

    def test_editing_keeps_choice_ids_when_one_is_removed(self):
        self.client.force_login(self.author)
        q = self.question('Q3', [('a', True), ('b', False), ('c', False)])
        ids = {c.text: c.pk for c in q.choices.all()}
        data = {'text': 'Q3', 'points': 1, 'grading_mode': 'inherit',
                'choice_id_0': ids['a'], 'choice_text_0': 'a', 'choice_ok_0': 'on',
                'choice_id_1': ids['c'], 'choice_text_1': 'c',        # 'b' supprimée, 'c' remonte
                'choice_id_2': '', 'choice_text_2': ''}
        self.client.post(reverse('exams:question_edit', args=[self.exam.pk, q.pk]), data)
        self.assertEqual({c.text: c.pk for c in q.choices.all()}, {'a': ids['a'], 'c': ids['c']})

    def test_foreign_choice_id_cannot_hijack_another_question(self):
        self.client.force_login(self.author)
        other_choice = self.q1.choices.first()
        q = self.question('Q3', [('a', True), ('b', False)])
        self.client.post(reverse('exams:question_edit', args=[self.exam.pk, q.pk]), {
            'text': 'Q3', 'points': 1, 'grading_mode': 'inherit',
            'choice_id_0': other_choice.pk, 'choice_text_0': 'pirate', 'choice_ok_0': 'on', 'choice_text_1': 'b'})
        other_choice.refresh_from_db()
        self.assertNotEqual(other_choice.text, 'pirate')

    def test_permissions(self):
        self.client.force_login(self.student)
        self.assertRedirects(self.client.get(reverse('exams:mine')), reverse('accounts:accueil'))
        other = mk('autre@t.ml')
        ContributorProfile.objects.create(user=other)
        self.client.force_login(other)
        for name, args in (('edit', [self.exam.pk]), ('question_new', [self.exam.pk])):
            self.assertEqual(self.client.get(reverse(f'exams:{name}', args=args)).status_code, 404)
        self.assertEqual(self.client.post(reverse('exams:action', args=[self.exam.pk]), {'action': 'archive'}).status_code, 404)

    def test_cannot_delete_question_or_exam_once_attempted(self):
        services.submit(services.start_attempt(self.student, self.exam)[0])
        self.client.force_login(self.author)
        self.client.post(reverse('exams:question_delete', args=[self.exam.pk, self.q1.pk]))
        self.assertTrue(Question.objects.filter(pk=self.q1.pk).exists())
        self.exam.status = 'draft'
        self.exam.save()
        self.client.post(reverse('exams:action', args=[self.exam.pk]), {'action': 'delete'})
        self.assertTrue(Exam.objects.filter(pk=self.exam.pk).exists())

    def test_regrade_action(self):
        a, _ = services.start_attempt(self.student, self.exam)
        services.save_answer(a, self.q2.pk, self.ids(self.q2, 'X'))
        services.submit(a)
        Choice.objects.filter(question=self.q2, text='X').update(is_correct=True)
        Choice.objects.filter(question=self.q2, text='Y').update(is_correct=False)
        self.client.force_login(self.author)
        self.client.post(reverse('exams:action', args=[self.exam.pk]), {'action': 'regrade'})
        a.refresh_from_db()
        self.assertEqual(a.score_half, 2)


# ---------------------------------------------------------------- import CSV
from . import csv_import


def csv_file(text, name='q.csv', encoding='utf-8'):
    return SimpleUploadedFile(name, text.encode(encoding), content_type='text/csv')


HEAD = 'question,a,b,c,d,e,f,g,h,correct,points,explication,notation\n'


class CsvImportTests(ExamBase):
    def test_template_itself_imports_cleanly(self):
        rows, errors = csv_import.parse(csv_file(csv_import.TEMPLATE))
        self.assertEqual(errors, [])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]['mode'], 'soft')
        self.assertEqual([ok for _, ok in rows[1]['choices']], [True, True, False, False])

    def test_semicolon_bom_and_cp1252(self):
        txt = 'question;a;b;correct\nÉléphant ?;oui;non;A\n'
        for enc in ('utf-8-sig', 'cp1252'):
            rows, errors = csv_import.parse(csv_file(txt, encoding=enc))
            self.assertEqual((errors, len(rows)), ([], 1), enc)
            self.assertEqual(rows[0]['text'], 'Éléphant ?')

    def test_all_or_nothing_with_line_numbers(self):
        txt = HEAD + 'Bonne,x,y,,,,,,,A,1,,\n' + ',x,y,,,,,,,A,1,,\n' + 'Une seule,x,,,,,,,,A,1,,\n' \
              + 'Lettre absente,x,y,,,,,,,C,1,,\n' + 'Tout juste,x,y,,,,,,,A B,1,,\n' + 'Points,x,y,,,,,,,A,99,,\n' + 'Mode,x,y,,,,,,,A,1,,bizarre\n'
        rows, errors = csv_import.parse(csv_file(txt))
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(errors), 6)
        self.assertTrue(errors[0].startswith('Ligne 3'))
        before = self.exam.questions.count()
        c = self.client
        ContributorProfile.objects.create(user=self.author)
        self.exam.status = 'draft'
        self.exam.save()
        c.force_login(self.author)
        r = c.post(reverse('exams:import_csv', args=[self.exam.pk]), {'file': csv_file(txt)})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Rien n'a été importé")
        self.assertEqual(self.exam.questions.count(), before)

    def test_bad_files(self):
        for data, name in ((b'', 'a.csv'), (b'PK\x03\x04\x00\x00', 'a.csv'), (b'a,b\n1,2\n', 'a.csv'), ((b'x' * (1024 * 1024 + 1)), 'a.csv')):
            rows, errors = csv_import.parse(SimpleUploadedFile(name, data))
            self.assertEqual(rows, [])
            self.assertTrue(errors, data[:10])

    def test_import_view_creates_drafts_and_is_blocked_on_published(self):
        ContributorProfile.objects.create(user=self.author)
        self.client.force_login(self.author)
        url = reverse('exams:import_csv', args=[self.exam.pk])
        self.assertRedirects(self.client.get(url), reverse('exams:edit', args=[self.exam.pk]))  # publié : refusé
        self.exam.status = 'draft'
        self.exam.save()
        r = self.client.post(url, {'file': csv_file(csv_import.TEMPLATE)})
        self.assertRedirects(r, reverse('exams:edit', args=[self.exam.pk]))
        self.assertEqual(self.exam.questions.count(), 4)
        self.assertEqual(self.exam.status, 'draft')
        last = self.exam.questions.last()
        self.assertEqual((last.position, last.grading_mode, last.points), (3, 'soft', 2))

    def test_wrong_extension_refused_and_html_stays_escaped(self):
        ContributorProfile.objects.create(user=self.author)
        self.exam.status = 'draft'
        self.exam.save()
        self.client.force_login(self.author)
        url = reverse('exams:import_csv', args=[self.exam.pk])
        self.client.post(url, {'file': SimpleUploadedFile('x.exe', b'a')})
        self.assertEqual(self.exam.questions.count(), 2)
        self.client.post(url, {'file': csv_file(HEAD + '"<script>alert(1)</script>",x,y,,,,,,,A,1,,\n')})
        self.client.force_login(self.student)
        self.exam.status = 'published'
        self.exam.save()
        a, _ = services.start_attempt(self.student, self.exam)
        self.assertNotIn('<script>alert(1)</script>', self.client.get(reverse('exams:take', args=[a.pk])).content.decode())

    def test_student_cannot_import_and_template_download(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse('exams:csv_template')).status_code, 302)
        ContributorProfile.objects.create(user=self.author)
        self.client.force_login(self.author)
        r = self.client.get(reverse('exams:csv_template'))
        self.assertEqual(r['Content-Type'], 'text/csv; charset=utf-8')
