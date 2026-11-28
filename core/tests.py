from django.test import TestCase
from django.urls import reverse

from accounts.models import User


class PublicPagesTests(TestCase):
    def test_home_public(self):
        r = self.client.get(reverse('core:home'))
        self.assertContains(r, "Tes cours, tes TD, tes examens corrigés")

    def test_home_redirects_authenticated_users(self):
        u = User.objects.create_user(email='a@t.ml', password='x' * 10, first_name='A', last_name='B')
        self.client.force_login(u)
        self.assertRedirects(self.client.get(reverse('core:home')), reverse('accounts:accueil'))

    def test_pwa_endpoints(self):
        sw = self.client.get('/sw.js')
        self.assertEqual(sw.status_code, 200)
        self.assertIn('javascript', sw['Content-Type'])
        self.assertEqual(sw['Service-Worker-Allowed'], '/')
        self.assertEqual(self.client.get('/manifest.webmanifest')['Content-Type'], 'application/manifest+json')
        self.assertEqual(self.client.get('/hors-ligne/').status_code, 200)

    def test_404_page(self):
        self.assertEqual(self.client.get('/n-existe-pas/').status_code, 404)

    def test_no_external_requests_in_pages(self):
        html = self.client.get(reverse('core:home')).content.decode()
        for host in ('googleapis', 'gstatic', 'cdn.', 'cdnjs', 'unpkg', 'jsdelivr'):
            self.assertNotIn(host, html)


class NavigationTests(TestCase):
    def test_only_existing_sections_are_listed(self):
        u = User.objects.create_user(email='a@t.ml', password='x' * 10, first_name='A', last_name='B')
        self.client.force_login(u)
        nav = [i['label'] for i in self.client.get(reverse('accounts:accueil')).context['NAV']]
        self.assertEqual(nav, ['Accueil', 'Apprendre', 'Examens', 'Analyses', 'Moi'])

    def test_creer_is_for_creators_only(self):
        student = User.objects.create_user(email='e@t.ml', password='x' * 10, first_name='E', last_name='L')
        self.client.force_login(student)
        self.assertRedirects(self.client.get(reverse('accounts:creer')), reverse('accounts:accueil'))
        staff = User.objects.create_user(email='s@t.ml', password='x' * 10, first_name='S', last_name='T', is_staff=True)
        self.client.force_login(staff)
        nav = [i['label'] for i in self.client.get(reverse('accounts:accueil')).context['NAV']]
        self.assertEqual(nav, ['Accueil', 'Apprendre', 'Créer', 'Analyses', 'Moi'])
        page = self.client.get(reverse('accounts:creer')).content.decode()
        for url in ('imports:upload', 'content:bulk', 'content:quick', 'content:todo', 'content:add'):
            self.assertIn(reverse(url), page)


class TemplateHygieneTests(TestCase):
    """La feuille de style reconnaît les champs par leur `type` : un <input> sans type s'afficherait sans style."""

    def test_every_input_has_a_type(self):
        import re
        from pathlib import Path
        from django.conf import settings
        bad = []
        for path in Path(settings.BASE_DIR, 'templates').rglob('*.html'):
            for tag in re.findall(r'<input\b[^>]*>', path.read_text()):
                if not re.search(r'\btype=', tag):
                    bad.append(f'{path.name}: {tag[:60]}')
        self.assertEqual(bad, [])

    def test_no_unknown_layout_classes(self):
        from pathlib import Path
        from django.conf import settings
        for path in Path(settings.BASE_DIR, 'templates').rglob('*.html'):
            self.assertNotIn('class="row"', path.read_text(), f'{path.name} : utilise « list-row » dans une liste')


class ClickableAffordanceTests(TestCase):
    """Garde-fou du design : ce qui est cliquable doit se voir (couleur de lien, flèche, contour)."""

    def test_css_rules_present(self):
        from pathlib import Path
        css = (Path(__file__).resolve().parent.parent / 'static/css/decel.css').read_text()
        for needle in ('a.tile::after', '--link:', '.list > a { color: var(--link)', '.btn-secondary { background: var(--surface); color: var(--link); border: 2px solid var(--link)'):
            self.assertIn(needle, css)

    def test_every_link_tile_has_a_kind_or_row_structure(self):
        from pathlib import Path
        bad = []
        for p in (Path(__file__).resolve().parent.parent / 'templates').rglob('*.html'):
            for line in p.read_text().splitlines():
                if '<a class="tile"' in line and 'tile-row' not in line and 'tile-row' not in p.read_text():
                    bad.append(f'{p.name}: {line.strip()[:80]}')
        self.assertEqual(bad, [], 'Une carte-lien sans icône ni structure : ' + str(bad))


class SeedDemoAndResumeTests(TestCase):
    def test_seed_demo_is_repeatable_and_resume_card_shows(self):
        from django.core.management import call_command
        from django.test import override_settings
        from io import StringIO
        with override_settings(DEBUG=True):
            call_command('seed_demo', stdout=StringIO())
            from content.models import Content
            n = Content.objects.count()
            call_command('seed_demo', stdout=StringIO())
            self.assertEqual(Content.objects.count(), n)
        self.client.login(username='demo-eleve@decel.test', password='Demo-pass-123')
        r = self.client.get('/accueil/')
        self.assertContains(r, 'Reprendre')
        self.assertContains(r, 'Antibiotiques')
        with override_settings(DEBUG=True):
            call_command('seed_demo', '--reset', stdout=StringIO())
        self.assertEqual(Content.objects.count(), n)   # supprimés puis recréés, sans doublon

    def test_seed_demo_refused_when_not_debug(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from django.test import override_settings
        with override_settings(DEBUG=False):
            with self.assertRaises(CommandError):
                call_command('seed_demo')

    def test_opening_a_chapter_sets_resume(self):
        from django.core.management import call_command
        from django.test import override_settings
        from io import StringIO
        from accounts.models import User
        from exams.models import Chapter
        with override_settings(DEBUG=True):
            call_command('seed_demo', stdout=StringIO())
        u = User.objects.get(email='demo-eleve@decel.test')
        ch = Chapter.objects.get(name='Paludisme')
        self.client.login(username=u.email, password='Demo-pass-123')
        self.client.get(ch.get_absolute_url())
        u.refresh_from_db()
        self.assertEqual(u.last_chapter_id, ch.pk)


class HelpGuideTests(TestCase):
    def setUp(self):
        from accounts.models import ContributorProfile
        self.u = User.objects.create_user('guide@t.ml', 'Secret-pass-123', first_name='G', last_name='G')
        ContributorProfile.objects.create(user=self.u)
        self.client.login(username='guide@t.ml', password='Secret-pass-123')

    def test_guides_seeded_and_shown_on_creer(self):
        r = self.client.get('/creer/')
        self.assertContains(r, 'Comment faire')
        self.assertContains(r, 'Import CSV')
        self.assertNotContains(r, 'Voir la vidéo')

    def test_video_button_appears_when_link_set(self):
        from core.models import HelpGuide
        HelpGuide.objects.filter(key='csv').update(video_url='https://youtu.be/abcdefghijk')
        self.assertContains(self.client.get('/creer/'), 'Voir la vidéo')

    def test_hidden_guide_not_shown(self):
        from core.models import HelpGuide
        HelpGuide.objects.filter(key='csv').update(is_active=False)
        self.assertNotContains(self.client.get('/creer/'), 'Créer beaucoup d')

    def test_only_youtube_links_accepted_in_admin_form(self):
        from core.admin import HelpGuideForm
        from core.models import HelpGuide
        g = HelpGuide.objects.get(key='csv')
        base = {'title': g.title, 'summary': g.summary, 'steps': g.steps, 'order': 1, 'is_active': 'on'}
        self.assertFalse(HelpGuideForm({**base, 'video_url': 'https://evil.example/x'}, instance=g).is_valid())
        self.assertTrue(HelpGuideForm({**base, 'video_url': 'https://www.youtube.com/watch?v=abcdefghijk'}, instance=g).is_valid())
