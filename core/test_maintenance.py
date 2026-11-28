from datetime import timedelta
from io import StringIO

from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from analytics.models import Pageview
from inbox.models import Notification


class HealthTests(TestCase):
    def test_health_ok_and_not_cached(self):
        r = self.client.get('/sante')
        self.assertEqual((r.status_code, r.content), (200, b'ok'))
        self.assertIn('no-store', r['Cache-Control'])

    def test_head_works(self):
        self.assertEqual(self.client.head('/sante').status_code, 200)

    def test_health_not_measured_and_not_indexed(self):
        self.client.get('/sante')
        self.assertEqual(Pageview.objects.count(), 0)
        self.assertIn('Disallow: /sante', self.client.get('/robots.txt').content.decode())

    def test_health_reports_db_failure(self):
        from unittest import mock
        with mock.patch('django.db.backends.base.base.BaseDatabaseWrapper.cursor', side_effect=RuntimeError('db down')):
            self.assertEqual(self.client.get('/sante').status_code, 503)


class MaintenanceTests(TestCase):
    def test_cleans_old_data_only(self):
        u = User.objects.create_user(email='a@t.ml', password='Secret-pass-123', first_name='A', last_name='B')
        old, recent = timezone.now() - timedelta(days=120), timezone.now() - timedelta(days=5)
        Notification.objects.create(user=u, text='vieille lue', read_at=old)
        Notification.objects.create(user=u, text='vieille non lue')
        Notification.objects.create(user=u, text='récente lue', read_at=recent)
        Notification.objects.filter(text__startswith='vieille').update(created_at=old)
        Session.objects.create(session_key='dead', session_data='x', expire_date=timezone.now() - timedelta(days=1))
        Session.objects.create(session_key='live', session_data='x', expire_date=timezone.now() + timedelta(days=1))
        Pageview.objects.create(path='/a', visitor='v')
        Pageview.objects.update(created_at=timezone.now() - timedelta(days=200))
        Pageview.objects.create(path='/b', visitor='v')
        out = StringIO()
        call_command('maintenance', stdout=out)
        self.assertEqual(sorted(Notification.objects.values_list('text', flat=True)), ['récente lue', 'vieille non lue'])
        self.assertEqual(list(Session.objects.values_list('session_key', flat=True)), ['live'])
        self.assertEqual(list(Pageview.objects.values_list('path', flat=True)), ['/b'])
