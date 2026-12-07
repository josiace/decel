"""Tests de l'API mobile : jetons, catalogue, contenus, examens, progression, portefeuille."""
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from catalog.models import Subject
from content.models import Content
from exams.models import Attempt, Choice, Exam, Question
from wallet import services as wallet_services
from wallet.models import DCTransaction


def mk_user(email, **extra):
    return User.objects.create_user(email=email, password='Secret-pass-123',
                                    first_name='Awa', last_name='Diallo', **extra)


def mk_published_content(author, subject, price_dc=0, kind=Content.Kind.COURSE, title='Cours de test'):
    content = Content(kind=kind, title=title, description='Desc', body='Texte du cours',
                      price_dc=price_dc, subject=subject, author=author,
                      status=Content.Status.PUBLISHED, published_at=timezone.now())
    content.save()
    return content


def mk_published_exam(author, subject, title='Examen de test', duration=0):
    exam = Exam(title=title, subject=subject, author=author,
                status=Exam.Status.PUBLISHED, published_at=timezone.now(),
                duration_minutes=duration, passing_percent=60)
    exam.save()
    q1 = Question.objects.create(exam=exam, text='2 + 2 ?')
    c_ok = Choice.objects.create(question=q1, text='4', is_correct=True)
    Choice.objects.create(question=q1, text='5', is_correct=False)
    q2 = Question.objects.create(exam=exam, text='3 x 3 ?')
    c2_ok = Choice.objects.create(question=q2, text='9', is_correct=True)
    Choice.objects.create(question=q2, text='6', is_correct=False)
    return exam, [q1, q2], [c_ok, c2_ok]


class ApiHelpersMixin:
    def login_token(self, user):
        response = self.client.post('/api/auth/connexion/',
                                    {'email': user.email, 'password': 'Secret-pass-123'},
                                    content_type='application/json')
        self.assertEqual(response.status_code, 200)
        return response.json()['jeton']

    def authed_get(self, token, url):
        return self.client.get(url, HTTP_AUTHORIZATION=f'Token {token}')

    def authed_post(self, token, url, data=None):
        return self.client.post(url, data or {}, content_type='application/json',
                                HTTP_AUTHORIZATION=f'Token {token}')


class AuthApiTests(ApiHelpersMixin, TestCase):
    def setUp(self):
        self.u = mk_user('awa@test.ml')

    def test_connexion_returns_token_and_user(self):
        response = self.client.post('/api/auth/connexion/',
                                    {'email': self.u.email, 'password': 'Secret-pass-123'},
                                    content_type='application/json')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['utilisateur']['email'], self.u.email)
        self.assertGreaterEqual(len(data['jeton']), 32)

    def test_connexion_rejects_bad_credentials(self):
        response = self.client.post('/api/auth/connexion/',
                                    {'email': self.u.email, 'password': 'wrong'},
                                    content_type='application/json')
        self.assertEqual(response.status_code, 401)

    def test_connexion_requires_body(self):
        response = self.client.post('/api/auth/connexion/', {},
                                    content_type='application/json')
        self.assertEqual(response.status_code, 400)

    def test_deconnexion_revokes_token(self):
        token = self.login_token(self.u)
        response = self.client.post('/api/auth/deconnexion/', {},
                                    content_type='application/json',
                                    HTTP_AUTHORIZATION=f'Token {token}')
        self.assertEqual(response.status_code, 200)
        me = self.client.get('/api/auth/me/', HTTP_AUTHORIZATION=f'Token {token}')
        self.assertEqual(me.status_code, 401)

    def test_deconnexion_requires_token(self):
        response = self.client.post('/api/auth/deconnexion/', {})
        self.assertEqual(response.status_code, 401)

    def test_me_works_with_session_or_token(self):
        token = self.login_token(self.u)
        self.assertEqual(self.authed_get(token, '/api/auth/me/').status_code, 200)
        self.client.force_login(self.u)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 200)

    def test_me_anonymous_is_401(self):
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 401)


class CatalogContentApiTests(ApiHelpersMixin, TestCase):
    def setUp(self):
        self.author = mk_user('author@test.ml')
        self.subject = Subject.objects.create(name='Anatomie')
        self.free = mk_published_content(self.author, self.subject, title='Cours gratuit')
        self.paid = mk_published_content(self.author, self.subject, price_dc=50, title='Cours payant')
        Content(kind=Content.Kind.COURSE, title='Brouillon caché', subject=self.subject,
                author=self.author, body='x').save()
        self.student = mk_user('eleve@test.ml')
        self.token = self.login_token(self.student)

    def test_catalogue_lists_subjects(self):
        response = self.authed_get(self.token, '/api/catalogue/')
        self.assertEqual(response.status_code, 200)
        names = [m['nom'] for m in response.json()['matieres']]
        self.assertEqual(names, ['Anatomie'])

    def test_contenus_lists_published_only(self):
        response = self.authed_get(self.token, '/api/contenus/')
        titles = [c['titre'] for c in response.json()['resultats']]
        self.assertIn('Cours gratuit', titles)
        self.assertNotIn('Brouillon caché', titles)

    def test_contenus_filters(self):
        response = self.authed_get(self.token, '/api/contenus/?gratuit=1')
        titles = [c['titre'] for c in response.json()['resultats']]
        self.assertEqual(titles, ['Cours gratuit'])
        response = self.authed_get(self.token, '/api/contenus/?q=payant')
        self.assertEqual(len(response.json()['resultats']), 1)

    def test_contenu_detail_free_accessible(self):
        response = self.authed_get(self.token, f'/api/contenus/{self.free.pk}/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['contenu']['texte'], 'Texte du cours')

    def test_contenu_detail_paid_requires_purchase(self):
        response = self.authed_get(self.token, f'/api/contenus/{self.paid.pk}/')
        self.assertEqual(response.status_code, 403)

    def test_contenu_detail_anonymous_401(self):
        response = self.client.get(f'/api/contenus/{self.free.pk}/')
        self.assertEqual(response.status_code, 401)

    def test_contenu_detail_unknown_404(self):
        response = self.authed_get(self.token, '/api/contenus/99999/')
        self.assertEqual(response.status_code, 404)


class ExamApiTests(ApiHelpersMixin, TestCase):
    def setUp(self):
        self.author = mk_user('author@test.ml')
        self.subject = Subject.objects.create(name='Mathématiques')
        self.exam, self.questions, self.correct = mk_published_exam(self.author, self.subject)
        self.student = mk_user('eleve@test.ml')
        self.token = self.login_token(self.student)

    def test_examens_list_and_detail(self):
        response = self.authed_get(self.token, '/api/examens/')
        self.assertEqual(response.json()['total'], 1)
        response = self.authed_get(self.token, f'/api/examens/{self.exam.pk}/')
        exam = response.json()['examen']
        self.assertEqual(exam['nb_questions'], 2)
        for question in exam['questions']:
            for proposition in question['propositions']:
                self.assertNotIn('is_correct', proposition)

    def test_demarrer_returns_questions_without_answers(self):
        response = self.authed_post(self.token, f'/api/examens/{self.exam.pk}/demarrer/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data['questions']), 2)
        self.assertFalse(data['deja_commencee'])
        self.assertTrue(Attempt.objects.filter(user=self.student, exam=self.exam).exists())

    def test_demarrer_resumes_existing_attempt(self):
        first = self.authed_post(self.token, f'/api/examens/{self.exam.pk}/demarrer/').json()
        second = self.authed_post(self.token, f'/api/examens/{self.exam.pk}/demarrer/').json()
        self.assertEqual(first['tentative_id'], second['tentative_id'])
        self.assertTrue(second['deja_commencee'])

    def test_reponses_saves_and_remettre_scores(self):
        self.authed_post(self.token, f'/api/examens/{self.exam.pk}/demarrer/')
        for question, correct in zip(self.questions, self.correct):
            response = self.authed_post(self.token, f'/api/examens/{self.exam.pk}/reponses/',
                                        {'question': question.pk, 'choices': [correct.pk]})
            self.assertEqual(response.status_code, 200)
        response = self.authed_post(self.token, f'/api/examens/{self.exam.pk}/remettre/')
        self.assertEqual(response.status_code, 200)
        result = response.json()['resultat']
        self.assertEqual(result['pourcentage'], 100)
        self.assertTrue(result['reussi'])

    def test_remettre_is_idempotent(self):
        self.authed_post(self.token, f'/api/examens/{self.exam.pk}/demarrer/')
        for question, correct in zip(self.questions, self.correct):
            self.authed_post(self.token, f'/api/examens/{self.exam.pk}/reponses/',
                             {'question': question.pk, 'choices': [correct.pk]})
        first = self.authed_post(self.token, f'/api/examens/{self.exam.pk}/remettre/').json()
        second = self.authed_post(self.token, f'/api/examens/{self.exam.pk}/remettre/').json()
        self.assertTrue(first['resultat']['reussi'])
        self.assertTrue(second['deja_remise'])
        self.assertEqual(first['resultat']['tentative_id'], second['resultat']['tentative_id'])

    def test_reponses_without_attempt_409(self):
        response = self.authed_post(self.token, f'/api/examens/{self.exam.pk}/reponses/',
                                    {'question': 1, 'choices': [1]})
        self.assertEqual(response.status_code, 409)

    def test_reponses_invalid_choice_409(self):
        self.authed_post(self.token, f'/api/examens/{self.exam.pk}/demarrer/')
        response = self.authed_post(self.token, f'/api/examens/{self.exam.pk}/reponses/',
                                    {'question': self.questions[0].pk, 'choices': [9999]})
        self.assertEqual(response.status_code, 409)

    def test_writes_reject_session_cookie(self):
        self.client.force_login(self.student)
        response = self.client.post(f'/api/examens/{self.exam.pk}/demarrer/', {},
                                    content_type='application/json')
        self.assertEqual(response.status_code, 401)

    def test_writes_require_token(self):
        response = self.client.post(f'/api/examens/{self.exam.pk}/demarrer/', {},
                                    content_type='application/json')
        self.assertEqual(response.status_code, 401)

    def test_remise_attribue_xp_via_services(self):
        self.authed_post(self.token, f'/api/examens/{self.exam.pk}/demarrer/')
        for question, correct in zip(self.questions, self.correct):
            self.authed_post(self.token, f'/api/examens/{self.exam.pk}/reponses/',
                             {'question': question.pk, 'choices': [correct.pk]})
        self.authed_post(self.token, f'/api/examens/{self.exam.pk}/remettre/')
        self.student.refresh_from_db()
        self.assertGreater(self.student.progress.xp, 0)


class ProgressApiTests(ApiHelpersMixin, TestCase):
    def setUp(self):
        self.u = mk_user('awa@test.ml')
        self.token = self.login_token(self.u)

    def test_progres_requires_auth(self):
        self.assertEqual(self.client.get('/api/progres/').status_code, 401)

    def test_progres_returns_level_and_badges(self):
        response = self.authed_get(self.token, '/api/progres/')
        self.assertEqual(response.status_code, 200)
        progression = response.json()['utilisateur']['progression']
        self.assertEqual(progression['niveau'], 1)
        self.assertEqual(response.json()['utilisateur']['badges'], [])

    def test_classement_periods(self):
        for periode in ('week', 'total', 'nimporte'):
            response = self.authed_get(self.token, f'/api/classement/?periode={periode}')
            self.assertEqual(response.status_code, 200)
        data = self.authed_get(self.token, '/api/classement/?periode=total').json()
        self.assertEqual(data['periode'], 'total')

    def test_classement_without_auth_has_no_rank(self):
        data = self.client.get('/api/classement/').json()
        self.assertIsNone(data['mon_rang'])


class WalletApiTests(ApiHelpersMixin, TestCase):
    def setUp(self):
        self.u = mk_user('awa@test.ml')
        self.token = self.login_token(self.u)

    def test_portefeuille_requires_auth(self):
        self.assertEqual(self.client.get('/api/portefeuille/').status_code, 401)

    def test_portefeuille_balance_and_transactions(self):
        wallet_services.credit(self.u, 100, DCTransaction.Kind.RECHARGE)
        wallet_services.debit(self.u, 30, DCTransaction.Kind.PURCHASE)
        response = self.authed_get(self.token, '/api/portefeuille/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['solde_dc'], 70)
        self.assertEqual(len(data['transactions']), 2)
        self.assertEqual(data['transactions'][0]['montant'], -30)
