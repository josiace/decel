"""
Tests de l'API mobile — authentification, wallet, examens (start/submit).
"""
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework.authtoken.models import Token

from accounts.models import User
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
