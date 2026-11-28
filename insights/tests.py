import json

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from accounts.models import ContributorProfile, User
from catalog.models import Subject
from content.models import Content, Purchase
from engagement.tests import Base as EngBase, mk
from exams.models import Chapter
from wallet.services import split_sale

from . import services


class Base(EngBase):
    def tag(self, exam, name):
        ch = Chapter.get_or_create_for(exam.subject, name)
        exam.questions.update(chapter=ch)
        return ch


class ServiceTests(Base):
    def test_subject_averages_and_weak(self):
        self.play(self.exam(), 5)
        other = Subject.objects.create(name='Chimie')
        e2 = self.exam(title='Chimie 1')
        e2.subject = other
        e2.save()
        self.play(e2, 2)
        rows = {r['subject']: r for r in services.subject_averages(self.student)}
        self.assertEqual(rows['Anatomie']['pct'], 100)
        self.assertFalse(rows['Anatomie']['weak'])
        self.assertEqual(rows['Chimie']['pct'], 40)
        self.assertTrue(rows['Chimie']['weak'])

    def test_trend_is_chronological(self):
        e = self.exam()
        self.play(e, 1)
        self.play(self.exam(title='B'), 5)
        self.assertEqual([p['pct'] for p in services.trend(self.student)], [20, 100])

    def test_chapter_stats_and_reliability(self):
        e = self.exam(n=5)
        self.tag(e, 'Os')
        self.play(e, 2)
        row = services.chapter_stats(self.student)[0]
        self.assertEqual((row['chapter'], row['pct'], row['answers'], row['reliable']), ('Os', 40, 5, True))
        e2 = self.exam(n=2, title='Petit')
        self.tag(e2, 'Muscles')
        self.play(e2, 2)
        rows = {r['chapter']: r for r in services.chapter_stats(self.student)}
        self.assertFalse(rows['Muscles']['reliable'])

    def test_cohort_hidden_below_five_and_author_excluded(self):
        e = self.exam()
        self.play(e, 4)
        for i in range(3):
            self.play(e, i, user=mk(f'x{i}@t.ml'))
        self.play(e, 0, user=self.author)  # l'auteur ne compte pas
        c = services.cohort_position(self.student)['exams'][0]
        self.assertFalse(c['enough'])
        self.assertEqual(c['participants'], 4)

    def test_cohort_position_when_enough(self):
        e = self.exam()
        self.play(e, 4)
        for i in range(4):
            self.play(e, i, user=mk(f'y{i}@t.ml'))  # 0,1,2,3 bonnes réponses : tous en dessous
        c = services.cohort_position(self.student)
        self.assertTrue(c['exams'][0]['enough'])
        self.assertEqual(c['exams'][0]['better_than'], 100)
        self.assertEqual(c['average'], 100)

    def test_contributor_stats(self):
        e = self.exam()
        for i in range(3):
            self.play(e, 5 if i == 0 else 1, user=mk(f'z{i}@t.ml'))
        self.play(e, 5, user=self.author)
        d = services.contributor_data(self.author)['exams'][0]
        self.assertEqual((d['participants'], d['attempts'], d['pass_rate']), (3, 3, 33))
        self.assertEqual(d['average'], 47)
        self.assertTrue(d['hardest'])

    def test_contributor_earnings_use_split_sale(self):
        c = Content.objects.create(kind='course', title='C', subject=self.subject, author=self.author, body='x', status='published', price_dc=33)
        Purchase.objects.create(user=self.student, content=c, price_paid=33)
        Purchase.objects.create(user=mk('b@t.ml'), content=c, price_paid=33)
        d = services.contributor_data(self.author)
        self.assertEqual(d['earned'], 2 * split_sale(33)[0])
        self.assertEqual(d['sales'], 2)


class ChapterTests(Base):
    def test_case_insensitive_unique(self):
        a = Chapter.get_or_create_for(self.subject, ' Os  longs ')
        b = Chapter.get_or_create_for(self.subject, 'os LONGS')
        self.assertEqual(a.pk, b.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Chapter.objects.create(subject=self.subject, name='OS longs')
        self.assertIsNone(Chapter.get_or_create_for(self.subject, '  '))


class ViewTests(Base):
    def setUp(self):
        super().setUp()
        e = self.exam()
        self.tag(e, 'Chapitre<script>alert(1)</script>')
        self.play(e, 3)
        self.staff = User.objects.create_user(email='s@t.ml', password='Secret-pass-123', first_name='S', last_name='T', is_staff=True)

    def login(self, u):
        self.client.force_login(u)

    def test_anonymous_redirected(self):
        for name in ('insights:me', 'insights:contributor'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302)
        self.assertEqual(self.client.get(reverse('insights:staff_user', args=[self.student.pk])).status_code, 302)

    def test_non_subscriber_sees_kpis_but_no_chart_data(self):
        self.login(self.student)
        r = self.client.get(reverse('insights:me'))
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn('Examens passés', html)
        self.assertNotIn('insights-data', html)
        self.assertNotIn('chart-trend', html)
        self.assertNotIn('Chapitre', html.replace('Chapitres', ''))
        self.assertIn(reverse('billing:home'), html)

    def test_subscriber_gets_charts_and_xss_is_escaped(self):
        from unittest import mock
        self.login(self.student)
        with mock.patch('insights.views.billing.is_subscriber', return_value=True):
            r = self.client.get(reverse('insights:me'))
        html = r.content.decode()
        self.assertIn('id="insights-data"', html)
        self.assertNotIn('<script>alert(1)</script>', html)

    def test_contributor_page_access(self):
        self.login(self.student)
        self.assertEqual(self.client.get(reverse('insights:contributor')).status_code, 302)
        self.login(self.author)
        r = self.client.get(reverse('insights:contributor'))
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('Questions les plus ratées', r.content.decode())

    def test_staff_user_page_is_staff_only(self):
        url = reverse('insights:staff_user', args=[self.student.pk])
        self.login(self.student)
        self.assertEqual(self.client.get(url).status_code, 302)
        self.login(self.staff)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertIn('insights-data', r.content.decode())
        self.assertEqual(self.client.get(reverse('insights:staff_user', args=[99999])).status_code, 404)

    def test_admin_user_page_links_to_data(self):
        self.login(User.objects.create_superuser(email='su@t.ml', password='Secret-pass-123'))
        url = reverse('insights:staff_user', args=[self.student.pk])
        r = self.client.get(reverse('admin:accounts_user_change', args=[self.student.pk]))
        self.assertContains(r, url)
        self.assertContains(self.client.get(reverse('admin:accounts_user_changelist')), url)
