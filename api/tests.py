"""
Tests de l'API mobile — authentification, wallet, examens (start/submit).
"""
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework.authtoken.models import Token

from accounts.models import User
from learning.models import Course, TD
from payments.models import DCPack, DCPackOrder
from exams.models import Exam, ExamSession, Question, Choice
from skills.models import Subject


def make_user(email='api@test.com', **kwargs):
    return User.objects.create_user(
        username=email.split('@')[0],
        email=email,
        password='testpass123',
        first_name='Api',
        last_name='Test',
        **kwargs,
    )


def make_exam_with_questions(creator=None, passing_score=60, time_limit=None, subject_name='Mathématiques'):
    subject = Subject.objects.create(name=subject_name)
    exam = Exam.objects.create(
        title='Test QCM',
        subject=subject,
        passing_score=passing_score,
        time_limit=time_limit,
        created_by=creator,
    )
    questions = []
    for i in range(2):
        question = Question.objects.create(exam=exam, text=f'Question {i + 1} ?', order=i)
        Choice.objects.create(question=question, text='Réponse A', is_correct=True, order=0)
        Choice.objects.create(question=question, text='Réponse B', is_correct=False, order=1)
        questions.append(question)
    return exam, questions


class AuthApiTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = make_user()

    def test_login_returns_token(self):
        response = self.client.post('/api/auth/login/', {
            'email': 'api@test.com',
            'password': 'testpass123',
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn('token', response.data)

    def test_me_requires_token(self):
        response = self.client.get('/api/auth/me/')
        self.assertEqual(response.status_code, 401)

    def test_me_with_token(self):
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        response = self.client.get('/api/auth/me/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['email'], 'api@test.com')


class ExamStartApiTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = make_user()
        self.token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')
        self.exam, self.questions = make_exam_with_questions()

    def test_start_creates_session_and_hides_correct_answers(self):
        response = self.client.post(f'/api/exams/{self.exam.id}/start/')
        self.assertEqual(response.status_code, 201)
        self.assertIn('session_id', response.data)
        self.assertEqual(len(response.data['questions']), 2)
        for question in response.data['questions']:
            self.assertNotIn('is_correct', question['choices'][0])
            self.assertEqual(len(question['choices']), 2)
        self.assertTrue(
            ExamSession.objects.filter(user=self.user, exam=self.exam, is_completed=False).exists()
        )

    def test_start_requires_authentication(self):
        self.client.credentials()
        response = self.client.post(f'/api/exams/{self.exam.id}/start/')
        self.assertIn(response.status_code, (401, 403))

    def test_creator_cannot_start_own_exam(self):
        creator = make_user(email='creator@test.com')
        exam, _ = make_exam_with_questions(creator=creator, subject_name='Physique')
        token = Token.objects.create(user=creator)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        response = self.client.post(f'/api/exams/{exam.id}/start/')
        self.assertEqual(response.status_code, 403)


class ExamSubmitApiTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = make_user()
        self.token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')
        self.exam, self.questions = make_exam_with_questions()
        self.client.post(f'/api/exams/{self.exam.id}/start/')
        self.session = ExamSession.objects.get(user=self.user, exam=self.exam, is_completed=False)

    def all_correct_answers(self):
        return {
            str(question.id): [
                choice.id for choice in question.choices.filter(is_correct=True)
            ]
            for question in self.questions
        }

    def test_submit_perfect_score_passes(self):
        response = self.client.post(
            f'/api/exams/{self.exam.id}/submit/',
            {'answers': self.all_correct_answers()},
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['score'], 100)
        self.assertTrue(response.data['passed'])
        self.assertTrue(response.data['is_best_attempt'])
        self.session.refresh_from_db()
        self.assertTrue(self.session.is_completed)

    def test_submit_requires_all_answers(self):
        answers = self.all_correct_answers()
        answers.pop(str(self.questions[0].id))
        response = self.client.post(
            f'/api/exams/{self.exam.id}/submit/',
            {'answers': answers},
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('unanswered_question_ids', response.data)

    def test_submit_without_session_fails(self):
        ExamSession.objects.all().delete()
        response = self.client.post(
            f'/api/exams/{self.exam.id}/submit/',
            {'answers': self.all_correct_answers()},
            format='json',
        )
        self.assertEqual(response.status_code, 400)

    def test_double_submit_fails(self):
        self.client.post(
            f'/api/exams/{self.exam.id}/submit/',
            {'answers': self.all_correct_answers()},
            format='json',
        )
        response = self.client.post(
            f'/api/exams/{self.exam.id}/submit/',
            {'answers': self.all_correct_answers()},
            format='json',
        )
        self.assertEqual(response.status_code, 400)

    def test_invalid_choice_rejected(self):
        answers = self.all_correct_answers()
        answers[str(self.questions[0].id)] = [999999]
        response = self.client.post(
            f'/api/exams/{self.exam.id}/submit/',
            {'answers': answers},
            format='json',
        )
        self.assertEqual(response.status_code, 400)


class AdminApiTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = make_user(email='admin@test.com', is_staff=True)
        self.token = Token.objects.create(user=self.admin)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')
        self.exam, self.questions = make_exam_with_questions()
        subject = Subject.objects.create(name='Histoire')
        self.course = Course.objects.create(
            title='Cours à publier',
            description='Desc',
            subject=subject,
            author=self.admin,
            is_published=False,
        )
        self.td = TD.objects.create(
            title='TD à publier',
            subject=subject,
            author=self.admin,
            is_published=True,
        )
        pack = DCPack.objects.create(name='Pack', dc_amount=100, price_cfa='2000')
        self.order = DCPackOrder.objects.create(
            user=self.admin,
            pack=pack,
            dc_amount=100,
            price_paid_cfa='2000',
            payment_method='orange_money',
            transaction_reference='OM-123',
            status='pending',
        )

    def test_overview_requires_staff(self):
        user = make_user(email='notadmin@test.com')
        token = Token.objects.create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        response = self.client.get('/api/admin/overview/')
        self.assertIn(response.status_code, (401, 403))

    def test_overview_counts(self):
        response = self.client.get('/api/admin/overview/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['total_users'], 1)
        self.assertEqual(response.data['total_courses'], 1)
        self.assertEqual(response.data['published_courses'], 0)
        self.assertEqual(response.data['total_tds'], 1)
        self.assertEqual(response.data['published_tds'], 1)
        self.assertEqual(response.data['pending_orders'], 1)

    def test_unpublished_content_list(self):
        response = self.client.get('/api/admin/courses/?published=false')
        self.assertEqual(response.status_code, 200)
        results = response.data['results']
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['title'], 'Cours à publier')
        self.assertFalse(results[0]['is_published'])

    def test_publish_and_unpublish_course(self):
        response = self.client.post(f'/api/admin/courses/{self.course.id}/publish/')
        self.assertEqual(response.status_code, 200)
        self.course.refresh_from_db()
        self.assertTrue(self.course.is_published)

        response = self.client.post(f'/api/admin/courses/{self.course.id}/unpublish/')
        self.assertEqual(response.status_code, 200)
        self.course.refresh_from_db()
        self.assertFalse(self.course.is_published)

    def test_publish_td(self):
        self.td.is_published = False
        self.td.save()
        response = self.client.post(f'/api/admin/tds/{self.td.id}/publish/')
        self.assertEqual(response.status_code, 200)
        self.td.refresh_from_db()
        self.assertTrue(self.td.is_published)

    def test_pending_orders_list(self):
        response = self.client.get('/api/admin/orders/?status=pending')
        self.assertEqual(response.status_code, 200)
        results = response.data['results']
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['transaction_reference'], 'OM-123')

    def test_validate_pending_order_credits_dc(self):
        response = self.client.post(f'/api/admin/orders/{self.order.id}/validate/')
        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'completed')
        self.admin.refresh_from_db()
        self.assertGreaterEqual(self.admin.dc_balance, 100)

    def test_reject_pending_order(self):
        response = self.client.post(f'/api/admin/orders/{self.order.id}/reject/')
        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'cancelled')

    def test_me_returns_is_staff(self):
        response = self.client.get('/api/auth/me/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['is_staff'])


class ProfileStatsTests(TestCase):
    """GET /api/auth/stats/ — compteurs de profil (miroir de la page profil du site)."""

    def setUp(self):
        self.user = make_user(email='stats@test.com')
        self.client = APIClient()
        self.token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')

    def test_stats_requires_authentication(self):
        self.client.credentials()
        response = self.client.get('/api/auth/stats/')
        self.assertEqual(response.status_code, 401)

    def test_stats_returns_profile_counters(self):
        response = self.client.get('/api/auth/stats/')
        self.assertEqual(response.status_code, 200)
        for key in ('total_xp', 'level', 'dc_balance', 'streak_days',
                    'badges_count', 'exams_taken', 'avg_score'):
            self.assertIn(key, response.data)
        self.assertEqual(response.data['exams_taken'], 0)
        self.assertEqual(response.data['total_xp'], self.user.total_xp)


class LeaderboardTests(TestCase):
    """GET /api/leaderboard/ — top 50 XP + rang de l'utilisateur courant."""

    def setUp(self):
        self.user = make_user(email='lb-me@test.com')
        self.user.total_xp = 30
        self.user.save()
        self.top = make_user(email='lb-top@test.com')
        self.top.total_xp = 120
        self.top.save()
        self.client = APIClient()
        self.client.credentials(
            HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.user).key}'
        )

    def test_leaderboard_requires_authentication(self):
        response = APIClient().get('/api/leaderboard/')
        self.assertIn(response.status_code, (401, 403))

    def test_leaderboard_orders_by_xp_and_marks_me(self):
        response = self.client.get('/api/leaderboard/')
        self.assertEqual(response.status_code, 200)
        entries = response.data['entries']
        self.assertEqual(entries[0]['name'], 'Api T.')
        self.assertFalse(entries[0]['is_me'])
        me_entry = next(entry for entry in entries if entry['is_me'])
        self.assertEqual(me_entry['total_xp'], 30)
        self.assertEqual(response.data['my_rank'], 2)


class FlashcardsTests(TestCase):
    """GET /api/exams/{id}/flashcards/ — questions avec réponses, sans session."""

    def setUp(self):
        self.exam, _ = make_exam_with_questions()
        self.user = make_user(email='fc@test.com')
        self.client = APIClient()
        self.client.credentials(
            HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.user).key}'
        )

    def test_flashcards_reveal_correct_answers(self):
        response = self.client.get(f'/api/exams/{self.exam.id}/flashcards/')
        self.assertEqual(response.status_code, 200)
        questions = response.data['questions']
        self.assertEqual(len(questions), 2)
        for question in questions:
            correct = [c for c in question['choices'] if c['is_correct']]
            self.assertEqual(len(correct), 1)

    def test_flashcards_requires_authentication(self):
        response = APIClient().get(f'/api/exams/{self.exam.id}/flashcards/')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data['error'], 'Non authentifié')
