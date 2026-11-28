from django.contrib.admin.sites import site
from django.test import TestCase
from django.urls import reverse

from accounts.models import ContributorProfile, User
from catalog.models import Subject
from content.models import Content
from core import moderation
from exams.models import Choice, Exam, Question


def mk(email, **kw):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name='A', last_name='B', **kw)


class ModerationTests(TestCase):
    def setUp(self):
        self.s = Subject.objects.create(name='Anat')
        self.u = mk('c@t.ml')
        self.profile = ContributorProfile.objects.create(user=self.u)
        self.staff = mk('s@t.ml', is_staff=True, is_superuser=True)

    def content(self, title='Cours', ready=True, author=None):
        return Content.objects.create(kind='course', title=title, subject=self.s, author=author or self.u,
                                      body='texte' if ready else '')

    def exam(self, ready=True, title='Partiel'):
        e = Exam.objects.create(title=title, subject=self.s, author=self.u)
        if ready:
            q = Question.objects.create(exam=e, text='Q', points=1, position=0)
            Choice.objects.create(question=q, text='A', is_correct=True, position=0)
            Choice.objects.create(question=q, text='B', is_correct=False, position=1)
        return e

    def test_untrusted_goes_pending_and_is_not_public(self):
        c = self.content()
        self.assertEqual(moderation.request_publication(c, self.u), 'pending')
        c.refresh_from_db()
        self.assertEqual(c.status, 'pending')
        self.client.force_login(mk('e@t.ml'))
        self.assertEqual(self.client.get(c.get_absolute_url()).status_code, 404)

    def test_trusted_and_staff_publish_directly(self):
        self.profile.is_trusted = True
        self.profile.save()
        u = User.objects.get(pk=self.u.pk)
        c = self.content('A')
        self.assertEqual(moderation.request_publication(c, u), 'published')
        c2 = self.content('B', author=self.staff)
        self.assertEqual(moderation.request_publication(c2, self.staff), 'published')
        self.assertEqual(Content.objects.filter(status='published').count(), 2)

    def test_inactive_trusted_profile_does_not_count(self):
        self.profile.is_trusted, self.profile.is_active = True, False
        self.profile.save()
        self.assertFalse(User.objects.get(pk=self.u.pk).publishes_directly)

    def test_not_ready_is_refused(self):
        with self.assertRaises(moderation.ModerationError):
            moderation.request_publication(self.content(ready=False), self.u)
        with self.assertRaises(moderation.ModerationError):
            moderation.request_publication(self.exam(ready=False), self.u)

    def test_approve_reject_withdraw(self):
        c = self.content()
        moderation.request_publication(c, self.u)
        moderation.reject(c, 'Corrige le titre')
        c.refresh_from_db()
        self.assertEqual((c.status, c.review_note), ('draft', 'Corrige le titre'))
        moderation.request_publication(c, self.u)
        c.refresh_from_db()
        self.assertEqual(c.review_note, '')
        moderation.withdraw(c)
        c.refresh_from_db()
        self.assertEqual(c.status, 'draft')
        moderation.request_publication(c, self.u)
        moderation.approve(c, self.staff)
        c.refresh_from_db()
        self.assertEqual((c.status, bool(c.published_at)), ('published', True))
        with self.assertRaises(moderation.ModerationError):
            moderation.approve(c, self.staff)

    def test_contributor_cannot_approve_via_views(self):
        c = self.content()
        moderation.request_publication(c, self.u)
        self.client.force_login(self.u)
        r = self.client.post(reverse('content:action', args=[c.pk]), {'action': 'publish'})
        c.refresh_from_db()
        self.assertEqual(c.status, 'pending')   # republier ne contourne pas la file
        self.client.post(reverse('content:action', args=[c.pk]), {'action': 'withdraw'})
        c.refresh_from_db()
        self.assertEqual(c.status, 'draft')

    def test_publish_all_mine_mixed(self):
        a, b = self.content('Prêt'), self.content('Vide', ready=False)
        e, e2 = self.exam(), self.exam(ready=False, title='Vide2')
        self.client.force_login(self.u)
        self.client.post(reverse('content:publish_all'))
        self.client.post(reverse('exams:publish_all'))
        for o in (a, b, e, e2):
            o.refresh_from_db()
        self.assertEqual([a.status, b.status, e.status, e2.status], ['pending', 'draft', 'pending', 'draft'])

    def test_admin_bulk_approve_and_reject_and_skip(self):
        items = [self.content(str(i)) for i in range(3)]
        for c in items:
            moderation.request_publication(c, self.u)
        bad = self.content('Cassé')
        moderation.request_publication(bad, self.u)
        Content.objects.filter(pk=bad.pk).update(body='')   # devenu invalide avant la validation
        e = self.exam()
        moderation.request_publication(e, self.u)
        self.client.force_login(self.staff)
        ids = [c.pk for c in items] + [bad.pk]
        r = self.client.post(reverse('admin:content_content_changelist'),
                             {'action': 'approve_selected', '_selected_action': ids}, follow=True)
        self.assertContains(r, '3 publié')
        self.assertContains(r, 'Cassé')
        self.assertEqual(Content.objects.filter(status='published').count(), 3)
        self.assertEqual(Content.objects.get(pk=bad.pk).status, 'pending')
        self.client.post(reverse('admin:exams_exam_changelist'), {'action': 'approve_selected', '_selected_action': [e.pk]})
        self.assertEqual(Exam.objects.get(pk=e.pk).status, 'published')

    def test_admin_trust_actions_and_staff_home(self):
        self.client.force_login(self.staff)
        self.client.post(reverse('admin:accounts_contributorprofile_changelist'),
                         {'action': 'trust_selected', '_selected_action': [self.profile.pk]})
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_trusted)
        self.client.post(reverse('admin:accounts_contributorprofile_changelist'),
                         {'action': 'untrust_selected', '_selected_action': [self.profile.pk]})
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.is_trusted)
        moderation.request_publication(self.content(), self.u)
        r = self.client.get(reverse('accounts:accueil'))
        self.assertContains(r, 'À valider')

    def test_non_staff_cannot_use_admin_actions(self):
        c = self.content()
        moderation.request_publication(c, self.u)
        self.client.force_login(self.u)
        self.client.post(reverse('admin:content_content_changelist'), {'action': 'approve_selected', '_selected_action': [c.pk]})
        c.refresh_from_db()
        self.assertEqual(c.status, 'pending')


class ImportPublishTests(TestCase):
    def test_publish_after_import_applies_trust_rule(self):
        from imports import engine
        from imports.samples import TEMPLATE_CSV
        for trusted in (False, True):
            u = mk(f'i{trusted}@t.ml')
            ContributorProfile.objects.create(user=u, is_trusted=trusted)
            u = User.objects.get(pk=u.pk)
            csv = TEMPLATE_CSV if isinstance(TEMPLATE_CSV, bytes) else TEMPLATE_CSV.encode('utf-8')
            plan = engine.build_plan(u, csv, b'', {}, False)
            stats = engine.apply_plan(u, plan, publish_after=True)
            done = stats['published'] if trusted else stats['pending']
            self.assertGreater(done, 0)
            self.assertEqual(stats['published' if not trusted else 'pending'], 0)


class AdminThemeTests(TestCase):
    def test_admin_index_has_dashboard_and_theme(self):
        su = mk('root@t.ml', is_staff=True, is_superuser=True)
        self.client.force_login(su)
        r = self.client.get(reverse('admin:index'))
        self.assertContains(r, 'admin-decel.css')
        self.assertContains(r, 'examens à valider')
        self.assertContains(r, "Retour au site")


class AdminHelpTests(TestCase):
    def test_every_registered_model_has_a_description(self):
        from django.contrib import admin
        from core.admin_help import help_for
        missing = [f'{m._meta.app_label}.{m._meta.model_name}' for m in admin.site._registry if not help_for(m._meta)]
        self.assertEqual(missing, [])

    def test_index_and_changelist_show_the_help(self):
        from accounts.models import User
        admin_user = User.objects.create_user(email='ad@t.ml', password='Secret-pass-123', first_name='A', last_name='B', is_staff=True, is_superuser=True)
        self.client.force_login(admin_user)
        self.assertContains(self.client.get('/admin/'), 'model-hint')
        self.assertContains(self.client.get('/admin/content/content/'), 'À quoi ça sert')
