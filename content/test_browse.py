from django.test import TestCase
from django.urls import reverse

from accounts.models import ContributorProfile, User
from catalog.models import GradeLevel, Subject, Track
from content.forms import ContentForm
from content.models import Content
from exams.models import Exam


def mk(email):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name='A', last_name='B')


class BrowseTests(TestCase):
    def setUp(self):
        self.author = mk('a@t.ml')
        ContributorProfile.objects.create(user=self.author)
        self.med = Track.objects.create(name='Médecine')
        self.pharma = Track.objects.create(name='Pharmacie')
        self.m3 = GradeLevel.objects.create(name='3e année', track=self.med, order=3)
        self.p3 = GradeLevel.objects.create(name='3e année', track=self.pharma, order=3)  # même nom, autre filière
        self.sub = Subject.objects.create(name='Pharmaco')
        self.client.force_login(mk('s@t.ml'))

    def make(self, kind, title, grade=None, **kw):
        return Content.objects.create(kind=kind, title=title, subject=self.sub, author=self.author, body='x',
                                      status=kw.pop('status', 'published'), grade_level=grade or self.m3, **kw)

    def test_same_year_name_allowed_in_two_tracks_but_not_twice_in_one(self):
        from django.db import IntegrityError, transaction
        GradeLevel.objects.create(name='Annee 1', track=self.med)
        with self.assertRaises(IntegrityError), transaction.atomic():
            GradeLevel.objects.create(name='ANNEE 1', track=self.med)
        self.assertEqual(str(self.m3), 'Médecine — 3e année')

    def test_full_path_on_content(self):
        c = self.make('course', 'Antalgiques')
        self.assertEqual(c.place, 'Médecine › 3e année › Pharmaco')
        r = self.client.get(c.get_absolute_url())
        self.assertContains(r, 'Médecine › 3e année › Pharmaco')

    def test_drill_down_pages_and_separation_between_tracks(self):
        self.make('course', 'Cours Med')
        self.make('course', 'Cours Pharma', grade=self.p3)
        land = self.client.get(reverse('content:list'))
        self.assertContains(land, 'Médecine')
        self.assertContains(land, 'Pharmacie')
        t = self.client.get(self.med.get_absolute_url())
        self.assertContains(t, '3e année')
        g = self.client.get(self.m3.get_absolute_url())
        self.assertContains(g, 'Pharmaco')
        hub = self.client.get(reverse('content:hub', args=[self.m3.pk, self.m3.slug, self.sub.slug]))
        self.assertContains(hub, 'Cours Med')
        self.assertNotContains(hub, 'Cours Pharma')  # une autre filière ne se mélange pas
        self.assertContains(hub, 'Médecine')  # fil d'Ariane

    def test_hub_lists_chapters_and_chapter_page_groups_everything(self):
        c = self.make('course', 'Cours X')
        self.make('summary', 'Résumé de X', course=c)
        td = self.make('td', 'TD de X', course=c)
        self.make('correction', 'Corrigé de X', td=td)
        self.make('td', 'TD orphelin')
        Exam.objects.create(title='Exam X', subject=self.sub, author=self.author, status='published', grade_level=self.m3, course=c)
        hub = self.client.get(reverse('content:hub', args=[self.m3.pk, self.m3.slug, self.sub.slug])).content.decode()
        self.assertIn('chapter-row', hub)
        self.assertIn(c.chapter.get_absolute_url(), hub)
        self.assertIn('Pas encore classés dans un chapitre', hub)
        self.assertIn('TD orphelin', hub)
        page = self.client.get(c.chapter.get_absolute_url()).content.decode()
        for t in ('Cours X', 'Résumé de X', 'TD de X', 'Exam X'):
            self.assertIn(t, page)
        self.assertNotIn('TD orphelin', page)
        self.assertIn('1 corrigé', page)
        self.assertLess(page.index('Cours X'), page.index('Résumé de X'))
        self.assertLess(page.index('Résumé de X'), page.index('TD de X'))

    def test_drafts_never_listed_and_empty_hub_is_404(self):
        self.make('course', 'Brouillon', status='draft')
        self.assertEqual(self.client.get(reverse('content:hub', args=[self.m3.pk, self.m3.slug, self.sub.slug])).status_code, 404)
        self.assertNotContains(self.client.get(self.m3.get_absolute_url()), 'Pharmaco')

    def test_wrong_slug_redirects(self):
        self.make('course', 'C')
        r = self.client.get(reverse('content:grade', args=[self.m3.pk, 'mauvais']))
        self.assertEqual(r.status_code, 301)


class SummaryTests(TestCase):
    def setUp(self):
        self.author = mk('b@t.ml')
        ContributorProfile.objects.create(user=self.author)
        self.sub = Subject.objects.create(name='Anat')
        self.course = Content.objects.create(kind='course', title='Cours', subject=self.sub, author=self.author, body='x', status='published')

    def test_summary_requires_a_course_in_the_form(self):
        data = {'title': 'R', 'subject': self.sub.pk, 'price_dc': 0, 'body': 'essentiel'}
        self.assertFalse(ContentForm(data, kind='summary', author=self.author).is_valid())
        ok = ContentForm({**data, 'course': self.course.pk}, kind='summary', author=self.author)
        self.assertTrue(ok.is_valid(), ok.errors)
        obj = ok.save()
        self.assertEqual((obj.kind, obj.course), ('summary', self.course))

    def test_course_page_lists_summary_and_summary_links_back(self):
        r = Content.objects.create(kind='summary', title='Résumé A', subject=self.sub, author=self.author, body='y',
                                   status='published', course=self.course)
        self.client.force_login(mk('c@t.ml'))
        self.assertContains(self.client.get(self.course.get_absolute_url()), 'Résumé pour réviser')
        page = self.client.get(r.get_absolute_url())
        self.assertContains(page, 'Lire le cours complet')

    def test_contributor_can_create_summary_via_url(self):
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(reverse('content:create', args=['resume'])).status_code, 200)
        self.assertEqual(self.client.get(reverse('content:create', args=['nimporte'])).status_code, 404)


class PerformanceTests(TestCase):
    """Garde-fous : le nombre de requêtes ne doit pas croître avec le nombre de contenus, et les grosses pages restent légères."""

    def setUp(self):
        from accounts.models import ContributorProfile, User
        from catalog.models import GradeLevel, Subject, Track
        self.u = User.objects.create_user(email='perf@t.ml', password='Secret-pass-123', first_name='P', last_name='P')
        ContributorProfile.objects.create(user=self.u)
        self.s = Subject.objects.create(name='Perf')
        self.g = GradeLevel.objects.create(name='Perf année', track=Track.objects.create(name='PerfT'), order=99)

    def fill(self, n):
        from content.models import Content
        for i in range(n):
            c = Content.objects.create(kind='course', title=f'L{i}', subject=self.s, author=self.u, body='x', status='published', grade_level=self.g)
            Content.objects.create(kind='td', title=f'T{i}', subject=self.s, author=self.u, body='x', status='published', grade_level=self.g, course=c)

    def count(self, url):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as q:
            r = self.client.get(url)
        self.assertEqual(r.status_code, 200, url)
        return len(q), len(r.content)

    def test_query_count_does_not_grow_with_data(self):
        self.client.force_login(self.u)
        urls = [reverse('content:mine'), reverse('content:hub', args=[self.g.pk, self.g.slug, self.s.slug]) if False else '/apprendre/?tout=1']
        self.fill(3)
        small = [self.count(u)[0] for u in urls]
        self.fill(40)
        big = [self.count(u)[0] for u in urls]
        self.assertEqual(small, big)

    def test_hub_is_paginated_and_light(self):
        self.fill(45)
        url = f'/apprendre/niveau/{self.g.pk}-{self.g.slug}/{self.s.slug}/'
        q1, size1 = self.count(url)
        q2, _ = self.count(url + '?page=3')
        self.assertLess(size1, 60000)
        self.assertEqual(q1, q2)
        html = self.client.get(url).content.decode()
        self.assertEqual(html.count('class="chapter-row"'), 20)
        self.assertIn('Chapitres suivants', html)
        self.assertEqual(self.client.get(url + '?page=3').content.decode().count('class="chapter-row"'), 5)

    def test_html_is_gzipped(self):
        r = self.client.get('/', HTTP_ACCEPT_ENCODING='gzip')
        self.assertEqual(r.get('Content-Encoding'), 'gzip')
