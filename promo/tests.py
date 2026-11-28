import threading
from datetime import timedelta

from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from billing.services import is_subscriber, subscription_end
from wallet.services import get_balance

from . import services
from .models import PromoCode, PromoFailure, Redemption


def mk(email):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name='A', last_name='B')


def code(c='BIENVENUE', kind='dc', value=50, **kw):
    return PromoCode.objects.create(code=c, kind=kind, value=value, **kw)


class RedeemTests(TestCase):
    def setUp(self):
        self.u = mk('u@t.ml')

    def test_dc_code_credits_once_and_normalizes(self):
        code()
        services.redeem(self.u, '  bien venue ')
        self.assertEqual(get_balance(self.u), 50)
        with self.assertRaises(services.PromoError):
            services.redeem(self.u, 'BIENVENUE')
        self.assertEqual(get_balance(self.u), 50)

    def test_days_code_activates_and_stacks(self):
        code('ESSAI7', 'days', 7)
        self.assertFalse(is_subscriber(self.u))
        services.redeem(self.u, 'ESSAI7')
        self.assertTrue(is_subscriber(self.u))
        end1 = subscription_end(self.u)
        code('ESSAI30', 'days', 30)
        services.redeem(self.u, 'ESSAI30')
        self.assertEqual(subscription_end(self.u) - end1, timedelta(days=30))

    def test_invalid_cases_share_one_message(self):
        code('OFF', is_active=False)
        code('OLD', expires_at=timezone.now() - timedelta(minutes=1))
        code('FULL', max_uses=1)
        services.redeem(mk('first@t.ml'), 'FULL')
        msgs = set()
        for c in ('NOPE', 'OFF', 'OLD', 'FULL'):
            with self.assertRaises(services.PromoError) as cm:
                services.redeem(self.u, c)
            msgs.add(str(cm.exception))
        self.assertEqual(msgs, {services.GENERIC})
        self.assertEqual(get_balance(self.u), 0)

    def test_guessing_is_throttled(self):
        code()
        for i in range(services.MAX_FAILURES):
            with self.assertRaises(services.PromoError):
                services.redeem(self.u, f'BAD{i}')
        self.assertEqual(PromoFailure.objects.filter(user=self.u).count(), services.MAX_FAILURES)
        with self.assertRaises(services.PromoError) as cm:
            services.redeem(self.u, 'BIENVENUE')  # même le bon code est refusé pendant le blocage
        self.assertIn('Trop', str(cm.exception))
        self.assertEqual(get_balance(self.u), 0)
        PromoFailure.objects.update(created_at=timezone.now() - timedelta(hours=2))
        services.redeem(self.u, 'BIENVENUE')
        self.assertEqual(get_balance(self.u), 50)

    def test_database_rules(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            code('ZERO', value=0)
        with self.assertRaises(IntegrityError), transaction.atomic():
            code('BADKIND', kind='gift')
        c = code('LOW')
        c2 = PromoCode.objects.get(pk=c.pk)
        c2.code = 'low'
        c2.save()
        self.assertEqual(c2.code, 'LOW')
        Redemption.objects.create(code=c, user=self.u, kind='dc', value=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Redemption.objects.create(code=c, user=self.u, kind='dc', value=1)

    def test_redemption_keeps_value_if_code_changes_later(self):
        c = code()
        r = services.redeem(self.u, 'BIENVENUE')
        c.value = 999
        c.save()
        r.refresh_from_db()
        self.assertEqual(r.value, 50)


class ViewTests(TestCase):
    def test_login_required_and_flow(self):
        url = reverse('promo:redeem')
        self.assertEqual(self.client.get(url).status_code, 302)
        u = mk('v@t.ml')
        self.client.force_login(u)
        code()
        r = self.client.post(url, {'code': 'nope'})
        self.assertContains(r, 'pas valide')
        r = self.client.post(url, {'code': 'bienvenue'}, follow=True)
        self.assertContains(r, '50 DC ajoutés')
        self.assertEqual(get_balance(u), 50)

    def test_billing_page_links_to_promo(self):
        self.client.force_login(mk('w@t.ml'))
        self.assertContains(self.client.get(reverse('billing:home')), reverse('promo:redeem'))


class ConcurrencyTests(TransactionTestCase):
    """PostgreSQL seulement : un code limité à 3 utilisations n'est jamais utilisé plus de 3 fois en parallèle."""

    @skipUnlessDBFeature('has_select_for_update')
    def test_max_uses_holds_under_parallel_requests(self):
        code('RARE', max_uses=3)
        users = [mk(f'p{i}@t.ml') for i in range(10)]
        outcomes = []

        def go(u):
            try:
                services.redeem(u, 'RARE')
                outcomes.append('ok')
            except services.PromoError:
                outcomes.append('no')
            finally:
                connection.close()

        threads = [threading.Thread(target=go, args=(u,)) for u in users]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(outcomes.count('ok'), 3)
        self.assertEqual(Redemption.objects.count(), 3)
