"""Tests de l'API hors ligne : paquet de révision, état pour reprise, synchronisation idempotente."""
from django.test import TestCase
from django.utils import timezone

from api.tests import (ApiHelpersMixin, mk_published_content, mk_published_exam, mk_user)
from catalog.models import Subject
from content.models import Content, Completion
from exams.models import Attempt


class OfflinePacketTests(ApiHelpersMixin, TestCase):
    def setUp(self):
        self.author = mk_user('author@test.ml')
        self.subject = Subject.objects.create(name='Anatomie')
        self.other_subject = Subject.objects.create(name='Chimie')
        self.free = mk_published_content(self.author, self.subject, title='Cours libre')
        self.paid = mk_published_content(self.author, self.subject, price_dc=50, title='Cours payant')
        self.exam, self.questions, self.correct = mk_published_exam(self.author, self.subject)
        mk_published_exam(self.author, self.other_subject, title='Examen chimie')
        self.student = mk_user('eleve@test.ml')
        self.token = self.login_token(self.student)

    def test_paquet_requires_auth(self):
        self.assertEqual(self.client.get('/api/hors-ligne/paquet/').status_code, 401)

    def test_paquet_contains_accessible_content_with_text(self):
        data = self.authed_get(self.token, '/api/hors-ligne/paquet/').json()
        titles = {c['titre']: c for c in data['contenus']}
        self.assertTrue(titles['Cours libre']['acces'])
        self.assertEqual(titles['Cours libre']['texte'], 'Texte du cours')
        self.assertFalse(titles['Cours payant']['acces'])
        self.assertNotIn('texte', titles['Cours payant'])

    def test_paquet_filters_by_subject_and_caps(self):
        data = self.authed_get(self.token, f'/api/hors-ligne/paquet/?matiere={self.subject.pk}').json()
        self.assertEqual(len(data['examens']), 1)
        self.assertEqual(len(data['contenus']), 2)
        for exam in data['examens']:
            for question in exam['questions']:
                for proposition in question['propositions']:
                    self.assertNotIn('is_correct', proposition)

    def test_paquet_limite(self):
        data = self.authed_get(self.token, '/api/hors-ligne/paquet/?limite=1').json()
        self.assertEqual(len(data['contenus']), 1)
        self.assertEqual(len(data['examens']), 1)


class OfflineStateTests(ApiHelpersMixin, TestCase):
    def setUp(self):
        self.author = mk_user('author@test.ml')
        self.subject = Subject.objects.create(name='Anatomie')
        self.exam, self.questions, self.correct = mk_published_exam(self.author, self.subject)
        self.student = mk_user('eleve@test.ml')
        self.token = self.login_token(self.student)

    def test_etat_requires_auth(self):
        self.assertEqual(self.client.get('/api/hors-ligne/etat/').status_code, 401)

    def test_etat_lists_in_progress_attempts_with_saved_answers(self):
        self.authed_post(self.token, f'/api/examens/{self.exam.pk}/demarrer/')
        self.authed_post(self.token, f'/api/examens/{self.exam.pk}/reponses/',
                         {'question': self.questions[0].pk, 'choices': [self.correct[0].pk]})
        data = self.authed_get(self.token, '/api/hors-ligne/etat/').json()
        self.assertEqual(len(data['tentatives']), 1)
        tentative = data['tentatives'][0]
        self.assertEqual(tentative['examen_id'], self.exam.pk)
        self.assertEqual(tentative['reponses'], {str(self.questions[0].pk): [self.correct[0].pk]})


class OfflineSyncTests(ApiHelpersMixin, TestCase):
    def setUp(self):
        self.author = mk_user('author@test.ml')
        self.subject = Subject.objects.create(name='Anatomie')
        self.exam, self.questions, self.correct = mk_published_exam(self.author, self.subject)
        self.content = mk_published_content(self.author, self.subject, title='Cours à terminer')
        self.student = mk_user('eleve@test.ml')
        self.token = self.login_token(self.student)

    def sync(self, body):
        return self.authed_post(self.token, '/api/hors-ligne/synchroniser/', body)

    def test_sync_requires_token(self):
        self.client.force_login(self.student)
        response = self.client.post('/api/hors-ligne/synchroniser/', {},
                                    content_type='application/json')
        self.assertEqual(response.status_code, 401)
        self.client.logout()
        self.assertEqual(self.client.post('/api/hors-ligne/synchroniser/', {},
                                          content_type='application/json').status_code, 401)

    def test_sync_replays_offline_exam_and_pays_once(self):
        body = {
            'tentatives': [{
                'examen': self.exam.pk,
                'reponses': [{'question': q.pk, 'choices': [c.pk]}
                             for q, c in zip(self.questions, self.correct)],
                'remettre': True,
            }],
        }
        response = self.sync(body)
        self.assertEqual(response.status_code, 200)
        entry = response.json()['tentatives'][0]
        self.assertTrue(entry['ok'])
        self.assertTrue(entry['resultat']['reussi'])
        self.student.refresh_from_db()
        xp_after_first = self.student.progress.xp
        self.assertGreater(xp_after_first, 0)

        second = self.sync(body).json()['tentatives'][0]
        self.assertTrue(second['deja_remise'])
        self.student.refresh_from_db()
        self.assertEqual(self.student.progress.xp, xp_after_first)
        self.assertEqual(Attempt.objects.filter(user=self.student, exam=self.exam).count(), 1)

    def test_sync_reports_answer_errors_without_blocking(self):
        response = self.sync({'tentatives': [{
            'examen': self.exam.pk,
            'reponses': [{'question': self.questions[0].pk, 'choices': [9999]}],
            'remettre': True,
        }]})
        entry = response.json()['tentatives'][0]
        self.assertTrue(entry['ok'])
        self.assertEqual(len(entry['erreurs_reponses']), 1)

    def test_sync_unknown_exam(self):
        response = self.sync({'tentatives': [{'examen': 99999, 'remettre': True}]})
        entry = response.json()['tentatives'][0]
        self.assertFalse(entry['ok'])
        self.assertEqual(entry['http'], 404)

    def test_sync_completed_contents_pays_once(self):
        response = self.sync({'contenus_termines': [self.content.pk]})
        entry = response.json()['contenus_termines'][0]
        self.assertTrue(entry['ok'])
        self.assertTrue(entry['nouveau'])
        self.assertTrue(Completion.objects.filter(user=self.student, content=self.content).exists())
        self.student.refresh_from_db()
        xp_after_first = self.student.progress.xp
        self.assertGreater(xp_after_first, 0)
        second = self.sync({'contenus_termines': [self.content.pk]}).json()['contenus_termines'][0]
        self.assertTrue(second['ok'])
        self.assertFalse(second['nouveau'])
        self.student.refresh_from_db()
        self.assertEqual(self.student.progress.xp, xp_after_first)

    def test_sync_completed_content_without_access(self):
        paid = mk_published_content(self.author, self.subject, price_dc=50, title='Payant')
        response = self.sync({'contenus_termines': [paid.pk]})
        entry = response.json()['contenus_termines'][0]
        self.assertFalse(entry['ok'])
        self.assertFalse(Completion.objects.filter(user=self.student, content=paid).exists())

    def test_sync_bad_body(self):
        self.assertEqual(self.sync({}).status_code, 200)
        self.assertEqual(self.sync({'tentatives': 'oops'}).status_code, 400)
        response = self.client.post('/api/hors-ligne/synchroniser/', 'not json',
                                    content_type='application/json',
                                    HTTP_AUTHORIZATION=f'Token {self.token}')
        self.assertEqual(response.status_code, 400)
