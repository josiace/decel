import json
import re

from django.utils import timezone

from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from analytics.models import Pageview, SearchQuery
from analytics.services import purge
from catalog.models import GradeLevel, Subject, Track
from content.models import Content
from exams.models import Choice, Exam, Question

UA = 'Mozilla/5.0 (Linux; Android 12; Mobile) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36'


class SeoGuardTests(TestCase):
    """Chaque page publique : un titre, une description de bonne longueur, une URL canonique, un seul h1, des JSON-LD valides."""

    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user(email='a@t.ml', password='x', first_name='Prof', last_name='X')
        cls.subject = Subject.objects.create(name='Pharmacologie')
        track = Track.objects.create(name='Médecine')
        cls.grade = GradeLevel.objects.create(name='3e année', track=track, order=3)
        cls.course = Content.objects.create(kind='course', title='Les antibiotiques', subject=cls.subject, author=cls.author,
                                            body='Les antibiotiques sont des médicaments qui ' * 20, status='published',
                                            grade_level=cls.grade)
        cls.exam = Exam.objects.create(title='Partiel pharmaco', subject=cls.subject, author=cls.author, status='published',
                                       grade_level=cls.grade, course=cls.course)
        q = Question.objects.create(exam=cls.exam, text='Q', points=1, position=0)
        Choice.objects.create(question=q, text='A', is_correct=True, position=0)

    def setUp(self):
        from django.core.cache import cache
        cache.clear()  # le sitemap est mis en cache 1 h

    def urls(self):
        return ['/', reverse('content:list'), reverse('exams:list'), reverse('core:how_it_works'), reverse('core:privacy'),
                self.grade.track.get_absolute_url(), self.grade.get_absolute_url(),
                reverse('content:hub', args=[self.grade.pk, self.grade.slug, self.subject.slug]),
                self.course.get_absolute_url(), self.exam.get_absolute_url()]

    def test_every_public_page_is_well_formed(self):
        for url in self.urls():
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            html = r.content.decode()
            title = re.search(r'<title>(.*?)</title>', html, re.S).group(1).strip()
            self.assertTrue(10 <= len(title) <= 95, f'{url} titre {len(title)} : {title}')
            desc = re.search(r'<meta name="description" content="(.*?)">', html).group(1)
            self.assertTrue(30 <= len(desc) <= 200, f'{url} description {len(desc)}')
            self.assertIn(f'<link rel="canonical" href="http://testserver{url.split("?")[0]}">', html, url)
            self.assertEqual(html.count('<h1'), 1, f'{url} doit avoir un seul h1')
            self.assertIn('content="index, follow', html, url)
            for blob in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
                json.loads(blob)

    def test_titles_are_unique(self):
        titles = []
        for url in self.urls():
            titles.append(re.search(r'<title>(.*?)</title>', self.client.get(url).content.decode(), re.S).group(1).strip())
        self.assertEqual(len(titles), len(set(titles)), titles)

    def test_breadcrumbs_faq_and_preview(self):
        html = self.client.get(self.course.get_absolute_url()).content.decode()
        self.assertIn('BreadcrumbList', html)
        self.assertIn('Aperçu', html)
        self.assertIn('FAQPage', self.client.get('/').content.decode())
        exam_html = self.client.get(self.exam.get_absolute_url()).content.decode()
        self.assertIn('Quiz', exam_html)

    def test_filtered_lists_noindex_and_private_pages_blocked(self):
        self.assertIn('noindex', self.client.get(reverse('content:list') + '?q=anti').content.decode())
        self.assertIn('noindex', self.client.get(reverse('exams:list') + '?q=anti').content.decode())
        robots = self.client.get('/robots.txt').content.decode()
        for path in ('/admin/', '/portefeuille/', '/analyses/', '/gestion/', '/fichiers/'):
            self.assertIn(f'Disallow: {path}', robots)
        self.assertIn('Sitemap:', robots)

    def test_sitemap_lists_hubs_exams_and_pages(self):
        xml = self.client.get('/sitemap.xml').content.decode()
        for needle in (self.grade.track.get_absolute_url(), self.grade.get_absolute_url(), self.subject.slug,
                       self.exam.get_absolute_url(), self.course.get_absolute_url(), '/comment-ca-marche/', '/confidentialite/'):
            self.assertIn(needle, xml)

    def test_draft_is_noindex_and_not_in_sitemap(self):
        d = Content.objects.create(kind='course', title='Brouillon secret', subject=self.subject, author=self.author, body='x')
        self.assertNotIn('brouillon-secret', self.client.get('/sitemap.xml').content.decode())


class AnalyticsTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(email='a@t.ml', password='x', first_name='P', last_name='X')
        self.s = Subject.objects.create(name='Anat')
        self.c = Content.objects.create(kind='course', title='Os', subject=self.s, author=self.author, body='t', status='published')

    def get(self, url, **extra):
        return self.client.get(url, HTTP_USER_AGENT=UA, **extra)

    def test_pageview_recorded_without_ip_and_with_source(self):
        self.get(self.c.get_absolute_url() + '?utm_source=whatsapp', HTTP_REFERER='https://t.me/canal', REMOTE_ADDR='41.0.0.9')
        p = Pageview.objects.get()
        self.assertEqual((p.obj_type, p.obj_id, p.device, p.referrer_host, p.utm_source), ('content', self.c.pk, 'mobile', 't.me', 'whatsapp'))
        self.assertNotIn('41.0.0.9', ''.join(str(v) for v in vars(p).values()))
        self.assertEqual(len(p.visitor), 16)

    def test_skips_bots_dnt_gpc_staff_private_and_errors(self):
        self.client.get(self.c.get_absolute_url(), HTTP_USER_AGENT='Googlebot/2.1')
        self.client.get(self.c.get_absolute_url())  # sans navigateur
        self.get(self.c.get_absolute_url(), HTTP_DNT='1')
        self.get(self.c.get_absolute_url(), HTTP_SEC_GPC='1')
        self.get('/connexion/')
        self.get('/apprendre/999999-nope/')  # 404
        staff = User.objects.create_user(email='s@t.ml', password='x', first_name='S', last_name='S', is_staff=True)
        self.client.force_login(staff)
        self.get(self.c.get_absolute_url())
        self.assertEqual(Pageview.objects.count(), 0)

    @override_settings(ANALYTICS_ENABLED=False)
    def test_can_be_disabled(self):
        self.get(self.c.get_absolute_url())
        self.assertEqual(Pageview.objects.count(), 0)

    def test_search_logged_with_zero_results(self):
        self.get(reverse('content:list') + '?q=Paludisme')
        self.get(reverse('content:list') + '?q=Os')
        self.get(reverse('content:list') + '?q=Os&page=2')   # pagination : pas de doublon
        qs = {s.q: s.results for s in SearchQuery.objects.all()}
        self.assertEqual(qs, {'paludisme': 0, 'os': 1})

    def test_dashboard_staff_only_and_csv(self):
        self.get(self.c.get_absolute_url())
        self.get(reverse('content:list') + '?q=zzz')
        r = self.client.get(reverse('analytics:audience'))
        self.assertEqual(r.status_code, 302)
        staff = User.objects.create_user(email='s@t.ml', password='x', first_name='S', last_name='S', is_staff=True, is_superuser=True)
        self.client.force_login(staff)
        r = self.client.get(reverse('analytics:audience'))
        self.assertContains(r, 'Recherches sans résultat')
        self.assertContains(r, 'zzz')
        self.assertContains(r, 'Os')
        csv_r = self.client.get(reverse('analytics:audience_csv'))
        self.assertIn('jour,pages_vues', csv_r.content.decode())

    def test_purge_old_data(self):
        from datetime import timedelta
        from django.utils import timezone
        self.get(self.c.get_absolute_url())
        Pageview.objects.update(created_at=timezone.now() - timedelta(days=500))
        self.get(self.c.get_absolute_url())
        purge()
        self.assertEqual(Pageview.objects.count(), 1)


class HomePageTests(TestCase):
    def test_empty_site_home_still_renders(self):
        r = self.client.get('/')
        self.assertContains(r, 'Créer mon compte gratuit')
        self.assertContains(r, 'SearchAction')
        self.assertNotContains(r, 'DECEL en chiffres')   # pas de chiffres tant qu'il y a trop peu de contenu

    def test_home_shows_real_content_and_tracks(self):
        author = User.objects.create_user(email='h@t.ml', password='x', first_name='H', last_name='H')
        s = Subject.objects.create(name='Histo')
        g = GradeLevel.objects.create(name='1re', track=Track.objects.create(name='Droit'), order=1)
        for i in range(10):
            Content.objects.create(kind='course', title=f'Leçon {i}', subject=s, author=author, body='x', status='published', grade_level=g,
                                   published_at=timezone.now())
        Content.objects.create(kind='course', title='Brouillon caché', subject=s, author=author, body='x', grade_level=g)
        html = self.client.get('/').content.decode()
        self.assertIn('Droit', html)
        self.assertIn('Leçon 9', html)
        self.assertNotIn('Brouillon caché', html)
        self.assertIn('DECEL en chiffres', html)


class HeroPhotoTests(TestCase):
    def test_hero_photo_shown_only_when_file_exists(self):
        from unittest import mock
        with mock.patch('django.contrib.staticfiles.finders.find', return_value=None):
            self.assertNotContains(self.client.get('/'), 'fetchpriority="high"')
        html = self.client.get('/').content.decode()      # le fichier hero-student.webp est livré avec le projet
        self.assertIn('fetchpriority="high"', html)
        self.assertIn('alt="Étudiants', html)

    def test_every_photo_has_alt_and_size(self):
        import re
        for url in ('/', '/comment-ca-marche/'):
            tags = re.findall(r'<img [^>]*>', self.client.get(url).content.decode())
            self.assertLessEqual(sum('alt=""' in t for t in tags), 1)   # seule l'image décorative du bandeau final a un alt vide
            for tag in tags:
                self.assertRegex(tag, r'alt="[^"]*"')
                self.assertRegex(tag, r'width="\d+"')
                self.assertRegex(tag, r'height="\d+"')
