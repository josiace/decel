from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from accounts.models import ContributorProfile, User
from catalog.models import GradeLevel, Subject, Track
from content.forms import ContentForm
from content.models import Content
from core import moderation


def mk(email):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name='A', last_name='B')


class PastPaperTests(TestCase):
    def setUp(self):
        self.author = mk('a@t.ml')
        ContributorProfile.objects.create(user=self.author)
        self.track = Track.objects.create(name='Médecine')
        self.grade = GradeLevel.objects.create(name='3e année', track=self.track)
        self.sub = Subject.objects.create(name='Pharmaco')

    def paper(self, year='2023-2024', session='1', status='published', **kw):
        return Content.objects.create(kind='past_paper', title=kw.pop('title', f'Pharmaco {year}'), subject=self.sub,
                                      author=self.author, body='x', status=status, grade_level=self.grade,
                                      academic_year=year, session=session, **kw)

    def test_paper_must_be_free(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.paper(price_dc=5)

    def test_period_label(self):
        self.assertEqual(self.paper().period, '2023-2024, 1re session')

    def form(self, **extra):
        data = {'subject': self.sub.pk, 'grade_level': self.grade.pk, 'body': 'x', 'academic_year': '2023-2024', 'session': '1'}
        data.update(extra)
        return ContentForm(data, kind=Content.Kind.PAST_PAPER, author=self.author)

    def test_form_builds_title_and_is_free(self):
        f = self.form()
        self.assertTrue(f.is_valid(), f.errors)
        obj = f.save()
        self.assertEqual(obj.title, 'Pharmaco, 2023-2024, 1re session')
        self.assertEqual(obj.price_dc, 0)

    def test_form_rejects_bad_year(self):
        for bad in ('2023-2025', '2023', 'abcd-efgh', '23-24'):
            self.assertFalse(self.form(academic_year=bad).is_valid(), bad)
        self.assertTrue(self.form(academic_year='2023/2024').is_valid())

    def test_publication_requires_year_and_session(self):
        p = self.paper(status='draft', year='', session='')
        with self.assertRaises(moderation.ModerationError):
            moderation.check_ready(p)

    def test_public_pages_and_corrections(self):
        p = self.paper()
        Content.objects.create(kind='correction', title='Corrigé 2023', subject=self.sub, author=self.author, body='x',
                               status='published', grade_level=self.grade, td=p)
        self.paper(year='2022-2023', session='2')
        self.paper(year='2021-2022', status='draft')
        r = self.client.get(reverse('content:papers'))
        self.assertContains(r, '3e année')
        self.assertContains(r, '2 sujets')
        r = self.client.get(reverse('content:papers_grade', args=[self.grade.pk, self.grade.slug]))
        self.assertContains(r, '2023-2024')
        self.assertContains(r, '2022-2023')
        self.assertNotContains(r, '2021-2022')
        self.assertContains(r, 'Corrigé')
        self.assertLess(r.content.decode().index('2023-2024'), r.content.decode().index('2022-2023'))
        self.assertContains(self.client.get(p.get_absolute_url()), 'Corrigé 2023')
        hub = self.client.get(reverse('content:hub', args=[self.grade.pk, self.grade.slug, self.sub.slug]))
        self.assertContains(hub, 'Anciens sujets')

    def test_empty_landing_is_noindex_and_sitemap_lists_it(self):
        r = self.client.get(reverse('content:papers'))
        self.assertContains(r, 'noindex')
        self.assertContains(self.client.get('/sitemap.xml'), 'sitemap')

    def test_contributor_can_open_creation_form(self):
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(reverse('content:create', args=['ancien-sujet'])).status_code, 200)
