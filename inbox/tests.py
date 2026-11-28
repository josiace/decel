from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from inbox import services
from inbox.models import Announcement, Notification, Thread


def mk(email, **kw):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name='A', last_name='B', **kw)


class MessagingTests(TestCase):
    def setUp(self):
        self.user = mk('u@t.ml')
        self.other = mk('o@t.ml')
        self.admin = mk('a@t.ml', is_staff=True, is_superuser=True)

    def test_staff_message_notifies_and_is_unread(self):
        t = services.start_thread(self.user, 'Bienvenue', 'Salut', from_staff=True, sender=self.admin)
        self.assertTrue(t.user_unread and not t.staff_unread)
        self.assertEqual(Notification.objects.filter(user=self.user).count(), 1)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('inbox:inbox')), 'Bienvenue')
        r = self.client.get(t.get_absolute_url())
        self.assertContains(r, 'Salut')
        t.refresh_from_db()
        self.assertFalse(t.user_unread)

    def test_user_reply_flags_staff(self):
        t = services.start_thread(self.user, 'Q', 'a', from_staff=True, sender=self.admin)
        self.client.force_login(self.user)
        self.client.post(t.get_absolute_url(), {'body': 'Merci !'})
        t.refresh_from_db()
        self.assertTrue(t.staff_unread)
        self.assertEqual(t.messages.count(), 2)

    def test_cannot_read_someone_elses_thread(self):
        t = services.start_thread(self.user, 'Privé', 'x', from_staff=True, sender=self.admin)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(t.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.post(t.get_absolute_url(), {'body': 'hack'}).status_code, 404)

    def test_login_required(self):
        self.assertEqual(self.client.get(reverse('inbox:inbox')).status_code, 302)

    def test_daily_limit_for_users_not_staff(self):
        for i in range(services.MAX_THREADS_PER_DAY):
            services.start_thread(self.user, f's{i}', 'x')
        with self.assertRaises(services.InboxError):
            services.start_thread(self.user, 'trop', 'x')
        services.start_thread(self.user, 'équipe', 'x', from_staff=True, sender=self.admin)

    def test_closed_thread_refuses_user_reply(self):
        t = services.start_thread(self.user, 'Q', 'a')
        t.is_closed = True
        t.save()
        with self.assertRaises(services.InboxError):
            services.add_message(t, self.user, 'encore', from_staff=False)

    def test_body_is_escaped(self):
        t = services.start_thread(self.user, 'Q', '<script>alert(1)</script>')
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(t.get_absolute_url()), '<script>alert(1)</script>')

    def test_notifications_page_marks_read(self):
        services.notify(self.user, 'Coucou', '/x/')
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('inbox:notifications')), 'Coucou')
        self.assertEqual(Notification.objects.filter(user=self.user, read_at__isnull=True).count(), 0)

    def test_bell_badge_shows_count(self):
        services.notify(self.user, 'N1')
        self.client.force_login(self.user)
        self.assertContains(self.client.get('/accueil/'), 'badge-count')

    def test_admin_action_sends_to_selected_users(self):
        self.client.force_login(self.admin)
        url = reverse('admin:accounts_user_changelist')
        data = {'action': 'send_message_action', '_selected_action': [self.user.pk, self.other.pk], 'apply': '1', 'subject': 'Info', 'body': 'Hello'}
        self.client.post(url, data)
        self.assertEqual(Thread.objects.filter(subject='Info').count(), 2)

    def test_admin_reply_from_thread_page(self):
        t = services.start_thread(self.user, 'Aide', 'help')
        self.client.force_login(self.admin)
        page = reverse('admin:inbox_thread_change', args=[t.pk])
        self.assertEqual(self.client.get(page).status_code, 200)
        t.refresh_from_db()
        self.assertFalse(t.staff_unread)
        self.client.post(page, {'subject': 'Aide', 'reply': 'Voilà', '_save': 'x'})
        t.refresh_from_db()
        self.assertTrue(t.user_unread)
        self.assertEqual(t.messages.filter(from_staff=True).count(), 1)


class AnnouncementTests(TestCase):
    def mk(self, **kw):
        kw.setdefault('text', 'Nouveau : anciens sujets')
        return Announcement.objects.create(**kw)

    def test_visible_to_everyone_on_home(self):
        self.mk()
        self.assertContains(self.client.get('/'), 'Nouveau : anciens sujets')

    def test_audience_filters(self):
        self.mk(text='Pour connectés', audience='members')
        self.assertNotContains(self.client.get('/'), 'Pour connectés')
        self.client.force_login(mk('u@t.ml'))
        self.assertContains(self.client.get('/accueil/'), 'Pour connectés')

    def test_dates_and_active_flag(self):
        self.mk(text='Futur', starts_at=timezone.now() + timedelta(days=1))
        self.mk(text='Passé', ends_at=timezone.now() - timedelta(days=1))
        self.mk(text='Éteint', is_active=False)
        page = self.client.get('/').content.decode()
        for t in ('Futur', 'Passé', 'Éteint'):
            self.assertNotIn(t, page)

    def test_dismiss_sets_cookie_and_hides(self):
        a = self.mk()
        r = self.client.post(reverse('inbox:dismiss', args=[a.pk]), {'next': '/'})
        self.assertEqual(r.status_code, 302)
        self.assertNotContains(self.client.get('/'), 'Nouveau : anciens sujets')

    def test_undismissible_stays(self):
        a = self.mk(dismissible=False)
        self.client.post(reverse('inbox:dismiss', args=[a.pk]))  # 404 : pas fermable
        self.assertContains(self.client.get('/'), 'Nouveau : anciens sujets')

    def test_dismiss_rejects_external_redirect(self):
        a = self.mk()
        r = self.client.post(reverse('inbox:dismiss', args=[a.pk]), {'next': 'https://evil.example/'})
        self.assertEqual(r['Location'], '/')

    def test_link_validation(self):
        from django.core.exceptions import ValidationError
        for bad in ('javascript:alert(1)', '//evil.com', 'http://x.y'):
            with self.assertRaises(ValidationError):
                self.mk(link_url=bad).full_clean()
        self.mk(link_url='/anciens-sujets/').full_clean()


class EventNotificationTests(TestCase):
    def setUp(self):
        from catalog.models import Subject
        from content.models import Content
        self.author = mk('au@t.ml')
        self.sub = Subject.objects.create(name='Chimie')
        self.c = Content.objects.create(kind='course', title='Cours X', subject=self.sub, author=self.author, body='x', status='pending')

    def test_reject_then_approve_each_notify_the_author_once(self):
        from core import moderation
        moderation.reject(self.c, 'Trop court')
        texts = [n.text for n in Notification.objects.filter(user=self.author)]
        self.assertEqual(len(texts), 1)
        self.assertIn('à revoir', texts[0])
        self.c.status = 'pending'
        self.c.save()
        moderation.approve(self.c)
        self.assertEqual(Notification.objects.filter(user=self.author, text__contains='est publié').count(), 1)


class InstalledAppTests(TestCase):
    def test_announcement_hidden_for_installed_app_when_flagged(self):
        Announcement.objects.create(text='Installe l\'appli !', hide_if_installed=True)
        Announcement.objects.create(text='Autre info', hide_if_installed=False)
        self.assertContains(self.client.get('/'), "Installe l&#x27;appli !")
        self.client.cookies['decel_installed'] = '1'
        page = self.client.get('/')
        self.assertNotContains(page, "Installe l&#x27;appli !")
        self.assertContains(page, 'Autre info')

    def test_no_automatic_banner_in_pages(self):
        page = self.client.get('/').content.decode()
        self.assertNotIn('data-install-bar', page)
        self.assertNotIn('offline-banner', page)

    def test_service_worker_version_follows_assets(self):
        r = self.client.get('/sw.js')
        self.assertNotContains(r, 'decel-v1')
        self.assertRegex(r.content.decode(), r"const VERSION = 'decel-[0-9a-f]{10}'")
