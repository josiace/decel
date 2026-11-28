import threading
from datetime import timedelta

from django.contrib.admin.sites import site
from django.db import IntegrityError, connection, transaction
from django.test import RequestFactory, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from wallet import services as wallet
from wallet.models import DCTransaction

from . import services
from .models import DCPack, PaymentRequest, PaymentSettings, Plan, SubscriptionPeriod

R = PaymentRequest


def mk(email, **kw):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name='A', last_name='B', **kw)


class Base(TestCase):
    def setUp(self):
        self.user = mk('eleve@t.ml')
        self.admin = mk('admin@t.ml', is_staff=True, is_superuser=True)
        self.pack = DCPack.objects.get(name='Standard')
        self.plan = Plan.objects.get(name='Premium mensuel')

    def ask(self, item=None, kind=R.Kind.RECHARGE, ref='CI240612.1234', method='orange', user=None):
        item = item or (self.pack if kind == R.Kind.RECHARGE else self.plan)
        return services.request_payment(user or self.user, kind, item.pk, method, ref)


class SeedTests(Base):
    def test_default_offers_exist_and_are_consistent(self):
        self.assertEqual(DCPack.objects.count(), 4)
        self.assertEqual([p.days for p in Plan.objects.all()], [30, 365])
        prices = list(DCPack.objects.order_by('price_fcfa').values_list('price_fcfa', 'dc'))
        rates = [p / d for p, d in prices]
        self.assertEqual(rates, sorted(rates, reverse=True))   # plus on achète, moins le DC coûte cher

    def test_database_rejects_free_or_empty_offers(self):
        for model, kw in ((DCPack, dict(name='x', price_fcfa=0, dc=10)), (DCPack, dict(name='y', price_fcfa=10, dc=0)),
                          (Plan, dict(name='z', price_fcfa=0, days=30))):
            with self.assertRaises(IntegrityError), transaction.atomic():
                model.objects.create(**kw)


class RequestTests(Base):
    def test_request_copies_amounts_so_later_price_changes_do_nothing(self):
        r = self.ask()
        self.pack.price_fcfa, self.pack.dc = 99999, 1
        self.pack.save()
        r.refresh_from_db()
        self.assertEqual((r.amount_fcfa, r.dc, r.status), (1000, 110, 'pending'))
        services.approve(r, self.admin)
        self.assertEqual(wallet.get_balance(self.user), 110)

    def test_reference_is_normalized_and_validated(self):
        r = self.ask(ref=' ci 2406.12-ab ')
        self.assertEqual(r.reference, 'CI2406.12-AB')
        for bad in ('', 'abc', 'x' * 41, 'ré<script>', '12 34 5'):
            with self.assertRaises(services.BillingError, msg=bad):
                self.ask(ref=bad, user=mk(f'{abs(hash(bad))}@t.ml'))

    def test_same_reference_cannot_be_used_twice_even_with_different_case(self):
        self.ask(ref='ABC123456')
        with self.assertRaises(services.BillingError):
            self.ask(ref='abc 123456', user=mk('autre@t.ml'))

    def test_same_reference_on_another_operator_is_allowed(self):
        self.ask(ref='ABC123456', method='orange')
        self.ask(ref='ABC123456', method='wave', user=mk('autre@t.ml'))

    def test_rejected_reference_can_be_resubmitted(self):
        r = self.ask(ref='ABC123456')
        services.reject(r, self.admin, 'Montant incorrect')
        self.ask(ref='ABC123456')

    def test_limit_of_pending_requests(self):
        for i in range(services.MAX_PENDING_PER_USER):
            self.ask(ref=f'REF00000{i}')
        with self.assertRaises(services.BillingError):
            self.ask(ref='REF999999')

    def test_inactive_or_unknown_offer_and_method_refused(self):
        self.pack.is_active = False
        self.pack.save()
        with self.assertRaises(services.BillingError):
            self.ask()
        with self.assertRaises(services.BillingError):
            services.request_payment(self.user, R.Kind.RECHARGE, 99999, 'orange', 'REF123456')
        with self.assertRaises(services.BillingError):
            self.ask(item=self.plan, kind=R.Kind.SUBSCRIPTION, method='bitcoin')
        with self.assertRaises(services.BillingError):
            services.request_payment(self.user, 'autre', 1, 'orange', 'REF123456')
        self.assertEqual(R.objects.count(), 0)


class ApprovalTests(Base):
    def test_recharge_credits_once(self):
        r = self.ask()
        services.approve(r, self.admin)
        with self.assertRaises(services.BillingError):
            services.approve(r, self.admin)
        self.assertEqual(wallet.get_balance(self.user), 110)
        tx = DCTransaction.objects.get()
        self.assertEqual((tx.kind, tx.amount), ('recharge', 110))
        r.refresh_from_db()
        self.assertEqual((r.status, r.reviewed_by), ('approved', self.admin))

    def test_reject_needs_reason_and_credits_nothing(self):
        r = self.ask()
        with self.assertRaises(services.BillingError):
            services.reject(r, self.admin, '  ')
        services.reject(r, self.admin, 'Paiement introuvable')
        with self.assertRaises(services.BillingError):
            services.approve(r, self.admin)
        self.assertEqual(wallet.get_balance(self.user), 0)

    def test_cannot_reject_after_approval(self):
        r = self.ask()
        services.approve(r, self.admin)
        with self.assertRaises(services.BillingError):
            services.reject(r, self.admin, 'trop tard')

    def test_subscription_activates_and_expires(self):
        r = self.ask(kind=R.Kind.SUBSCRIPTION)
        self.assertFalse(services.is_subscriber(self.user))
        services.approve(r, self.admin)
        self.assertTrue(services.is_subscriber(self.user))
        end = services.subscription_end(self.user)
        self.assertAlmostEqual((end - timezone.now()).days, 29, delta=1)
        SubscriptionPeriod.objects.update(starts_at=timezone.now() - timedelta(days=40), ends_at=timezone.now() - timedelta(days=10))
        self.assertFalse(services.is_subscriber(self.user))

    def test_renewal_extends_from_current_end_not_from_today(self):
        services.approve(self.ask(kind=R.Kind.SUBSCRIPTION, ref='REF000001'), self.admin)
        first_end = services.subscription_end(self.user)
        services.approve(self.ask(kind=R.Kind.SUBSCRIPTION, ref='REF000002'), self.admin)
        self.assertEqual(services.subscription_end(self.user), first_end + timedelta(days=30))

    def test_expired_then_renewal_starts_now(self):
        services.approve(self.ask(kind=R.Kind.SUBSCRIPTION, ref='REF000001'), self.admin)
        SubscriptionPeriod.objects.update(starts_at=timezone.now() - timedelta(days=40), ends_at=timezone.now() - timedelta(days=10))
        services.approve(self.ask(kind=R.Kind.SUBSCRIPTION, ref='REF000002'), self.admin)
        self.assertAlmostEqual((services.subscription_end(self.user) - timezone.now()).days, 29, delta=1)

    def test_staff_counts_as_subscriber_anonymous_does_not(self):
        self.assertTrue(services.is_subscriber(self.admin))
        from django.contrib.auth.models import AnonymousUser
        self.assertFalse(services.is_subscriber(AnonymousUser()))

    def test_database_rejects_inconsistent_requests(self):
        for kw in (dict(kind='recharge', dc=0, days=0), dict(kind='recharge', dc=10, days=5), dict(kind='subscription', dc=5, days=30)):
            with self.assertRaises(IntegrityError), transaction.atomic():
                R.objects.create(user=self.user, label='x', amount_fcfa=100, method='orange', reference='ABCDEF', **kw)


class AdminTests(Base):
    def run_action(self, name, ids):
        ma = site._registry[PaymentRequest]
        request = RequestFactory().post('/')
        request.user = self.admin
        request.session, request._messages = {}, type('M', (), {'add': lambda *a, **k: None})()
        getattr(ma, name)(request, PaymentRequest.objects.filter(pk__in=ids))

    def test_bulk_approve_and_reject(self):
        a, b = self.ask(ref='REF000001'), self.ask(ref='REF000002')
        self.run_action('approve_selected', [a.pk])
        self.run_action('reject_selected', [b.pk])
        a.refresh_from_db(), b.refresh_from_db()
        self.assertEqual((a.status, b.status), ('approved', 'rejected'))
        self.assertTrue(b.admin_note)
        self.run_action('approve_selected', [a.pk])      # rejouer ne double pas le crédit
        self.assertEqual(wallet.get_balance(self.user), 110)

    def test_requests_are_read_only_in_admin(self):
        ma = site._registry[PaymentRequest]
        request = RequestFactory().get('/')
        request.user = self.admin
        self.assertFalse(ma.has_add_permission(request))
        self.assertFalse(ma.has_delete_permission(request))
        self.assertIn('amount_fcfa', ma.get_readonly_fields(request))


class ViewTests(Base):
    def test_pages_require_login(self):
        for url in (reverse('billing:home'), reverse('billing:requests'), reverse('billing:new', args=['recharge', self.pack.pk])):
            self.assertEqual(self.client.get(url).status_code, 302)

    def test_full_flow_through_views(self):
        cfg = PaymentSettings.load()
        cfg.orange_number, cfg.account_name = '70 00 00 00', 'DECEL'
        cfg.save()
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('billing:home')), '110 DC')
        page = self.client.get(reverse('billing:new', args=['recharge', self.pack.pk]))
        self.assertContains(page, '70 00 00 00')
        r = self.client.post(reverse('billing:new', args=['recharge', self.pack.pk]), {'method': 'orange', 'reference': 'CI240612.1234'})
        self.assertRedirects(r, reverse('billing:requests'))
        self.assertContains(self.client.get(reverse('billing:requests')), 'En attente')
        services.reject(PaymentRequest.objects.get(), self.admin, 'Montant incorrect')
        self.assertContains(self.client.get(reverse('billing:requests')), 'Montant incorrect')

    def test_error_is_shown_and_input_kept(self):
        self.client.force_login(self.user)
        r = self.client.post(reverse('billing:new', args=['recharge', self.pack.pk]), {'method': 'orange', 'reference': 'x'})
        self.assertContains(r, 'La référence doit contenir')
        self.assertContains(r, 'value="x"')
        self.assertEqual(R.objects.count(), 0)

    def test_unknown_kind_and_inactive_offer(self):
        self.client.force_login(self.user)
        self.assertRedirects(self.client.get(reverse('billing:new', args=['pirate', 1])), reverse('billing:home'))
        self.plan.is_active = False
        self.plan.save()
        self.assertEqual(self.client.get(reverse('billing:new', args=['abonnement', self.plan.pk])).status_code, 404)

    def test_users_only_see_their_own_requests(self):
        self.ask(ref='SECRET123456')
        self.client.force_login(mk('voisin@t.ml'))
        self.assertNotContains(self.client.get(reverse('billing:requests')), 'SECRET123456')

    def test_user_texts_are_escaped(self):
        cfg = PaymentSettings.load()
        cfg.instructions = '<script>alert(1)</script>'
        cfg.save()
        self.client.force_login(self.user)
        page = self.client.get(reverse('billing:new', args=['recharge', self.pack.pk]))
        self.assertNotContains(page, '<script>alert(1)</script>')

    def test_wallet_page_links_to_recharge(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('wallet:home')), reverse('billing:home'))


class ConcurrencyTests(TransactionTestCase):
    """PostgreSQL seulement : 10 validations simultanées de la même demande ne créditent qu'une fois."""

    @skipUnlessDBFeature('has_select_for_update')
    def test_parallel_approvals_credit_once(self):
        user, admin = mk('e@t.ml'), mk('a@t.ml', is_staff=True)
        pack = DCPack.objects.get(name='Standard')
        r = services.request_payment(user, R.Kind.RECHARGE, pack.pk, 'orange', 'REF000001')
        outcomes = []

        def go():
            try:
                services.approve(r, admin)
                outcomes.append('ok')
            except services.BillingError:
                outcomes.append('refused')
            finally:
                connection.close()

        threads = [threading.Thread(target=go) for _ in range(10)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(outcomes.count('ok'), 1)
        self.assertEqual(wallet.get_balance(user), 110)
