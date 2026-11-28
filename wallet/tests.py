import threading
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse

from accounts.models import User
from wallet import services
from wallet.models import DCTransaction, Wallet
from wallet.services import InsufficientFunds, InvalidAmount, WalletError

K = DCTransaction.Kind


def mk(email):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name='A', last_name='B')


class LedgerTests(TestCase):
    def setUp(self):
        self.u = mk('a@t.ml')

    def test_credit_then_debit_updates_balance_and_ledger(self):
        services.credit(self.u, 100, K.RECHARGE)
        tx = services.debit(self.u, 30, K.PURCHASE)
        self.assertEqual(services.get_balance(self.u), 70)
        self.assertEqual((tx.amount, tx.balance_after), (-30, 70))

    def test_balance_always_equals_sum_of_ledger(self):
        for op, amount in [(services.credit, 50), (services.debit, 20), (services.credit, 7), (services.debit, 5)]:
            op(self.u, amount, K.ADJUSTMENT)
        total = sum(DCTransaction.objects.filter(wallet__user=self.u).values_list('amount', flat=True))
        self.assertEqual(total, services.get_balance(self.u))

    def test_insufficient_funds_changes_nothing(self):
        services.credit(self.u, 10, K.RECHARGE)
        with self.assertRaises(InsufficientFunds):
            services.debit(self.u, 11, K.PURCHASE)
        self.assertEqual(services.get_balance(self.u), 10)
        self.assertEqual(DCTransaction.objects.count(), 1)

    def test_invalid_amounts_are_refused(self):
        for bad in (0, -5, 1.5, '10', True, None, 1_000_001):
            with self.assertRaises(InvalidAmount, msg=repr(bad)):
                services.credit(self.u, bad, K.RECHARGE)
            with self.assertRaises(InvalidAmount, msg=repr(bad)):
                services.debit(self.u, bad, K.PURCHASE)
        self.assertEqual(DCTransaction.objects.count(), 0)

    def test_unknown_user_balance_is_zero(self):
        self.assertEqual(services.get_balance(self.u), 0)


class IdempotencyTests(TestCase):
    def setUp(self):
        self.u = mk('a@t.ml')

    def test_replay_with_same_key_applies_once(self):
        first = services.credit(self.u, 50, K.RECHARGE, idempotency_key='order:1')
        again = services.credit(self.u, 50, K.RECHARGE, idempotency_key='order:1')
        self.assertEqual(first.pk, again.pk)
        self.assertEqual(services.get_balance(self.u), 50)

    def test_same_key_for_a_different_operation_is_refused(self):
        services.credit(self.u, 50, K.RECHARGE, idempotency_key='order:1')
        with self.assertRaises(WalletError):
            services.credit(self.u, 60, K.RECHARGE, idempotency_key='order:1')
        with self.assertRaises(WalletError):
            services.credit(mk('b@t.ml'), 50, K.RECHARGE, idempotency_key='order:1')
        self.assertEqual(services.get_balance(self.u), 50)


class LedgerIntegrityTests(TestCase):
    def setUp(self):
        self.u = mk('a@t.ml')
        self.tx = services.credit(self.u, 10, K.RECHARGE)

    def test_transactions_cannot_be_edited_or_deleted(self):
        self.tx.amount = 999
        with self.assertRaises(ValueError):
            self.tx.save()
        with self.assertRaises(ValueError):
            self.tx.delete()
        with self.assertRaises(ValueError):
            DCTransaction.objects.all().delete()
        with self.assertRaises(ValueError):
            DCTransaction.objects.update(amount=1)

    def test_database_refuses_a_negative_balance(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Wallet.objects.filter(user=self.u).update(balance=-1)

    def test_database_refuses_zero_amount_rows(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            DCTransaction.objects.create(wallet=self.u.wallet, kind=K.ADJUSTMENT, amount=0, balance_after=10)


class SaleTests(TestCase):
    def setUp(self):
        self.buyer, self.seller = mk('buyer@t.ml'), mk('seller@t.ml')
        services.credit(self.buyer, 200, K.RECHARGE)

    def test_split_is_integer_and_sums_to_price(self):
        self.assertEqual(services.split_sale(100), (75, 25))
        self.assertEqual(services.split_sale(3), (2, 1))
        self.assertEqual(services.split_sale(1), (0, 1))
        for price in range(1, 500):
            creator, platform = services.split_sale(price)
            self.assertEqual(creator + platform, price)
            self.assertTrue(creator >= 0 and platform >= 0)

    def test_purchase_pays_creator_share(self):
        services.pay_for_content(self.buyer, self.seller, 100, 'content:1')
        self.assertEqual(services.get_balance(self.buyer), 100)
        self.assertEqual(services.get_balance(self.seller), 75)

    def test_double_click_charges_once(self):
        services.pay_for_content(self.buyer, self.seller, 100, 'content:1')
        services.pay_for_content(self.buyer, self.seller, 100, 'content:1')
        self.assertEqual(services.get_balance(self.buyer), 100)
        self.assertEqual(services.get_balance(self.seller), 75)

    def test_cannot_buy_own_content(self):
        with self.assertRaises(WalletError):
            services.pay_for_content(self.buyer, self.buyer, 10, 'content:1')
        self.assertEqual(services.get_balance(self.buyer), 200)

    def test_insufficient_buyer_leaves_everything_untouched(self):
        with self.assertRaises(InsufficientFunds):
            services.pay_for_content(self.buyer, self.seller, 500, 'content:9')
        self.assertEqual(services.get_balance(self.buyer), 200)
        self.assertEqual(services.get_balance(self.seller), 0)
        self.assertEqual(DCTransaction.objects.count(), 1)

    def test_seller_credit_failure_rolls_back_the_buyer_debit(self):
        original = services.credit

        def boom(*a, **k):
            raise WalletError('panne')
        services.credit = boom
        try:
            with self.assertRaises(WalletError):
                services.pay_for_content(self.buyer, self.seller, 100, 'content:2')
        finally:
            services.credit = original
        self.assertEqual(services.get_balance(self.buyer), 200)

    def test_price_one_gives_nothing_to_creator_but_charges_buyer(self):
        services.pay_for_content(self.buyer, self.seller, 1, 'content:3')
        self.assertEqual(services.get_balance(self.buyer), 199)
        self.assertEqual(DCTransaction.objects.filter(wallet__user=self.seller).count(), 0)


class WalletPageTests(TestCase):
    def test_requires_login(self):
        self.assertEqual(self.client.get(reverse('wallet:home')).status_code, 302)

    def test_shows_own_history_only(self):
        a, b = mk('a@t.ml'), mk('b@t.ml')
        services.credit(a, 42, K.RECHARGE, 'Recharge test A')
        services.credit(b, 77, K.RECHARGE, 'Recharge secrète B')
        self.client.force_login(a)
        r = self.client.get(reverse('wallet:home'))
        self.assertContains(r, '42 DC')
        self.assertNotContains(r, 'secrète B')
        self.assertNotContains(r, '77 DC')

    def test_balance_chip_in_header(self):
        a = mk('a@t.ml')
        services.credit(a, 15, K.RECHARGE)
        self.client.force_login(a)
        self.assertContains(self.client.get(reverse('accounts:accueil')), 'aria-label="Mon solde : 15 DC"')


class AdminAndCommandTests(TestCase):
    def test_admin_cannot_add_edit_or_delete_ledger(self):
        root = User.objects.create_superuser(email='root@t.ml', password='x' * 10, first_name='R', last_name='T')
        self.client.force_login(root)
        self.assertEqual(self.client.get('/admin/wallet/dctransaction/add/').status_code, 403)
        self.assertEqual(self.client.get('/admin/wallet/wallet/add/').status_code, 403)

    def test_adjust_command_credits_and_debits_with_reason(self):
        u = mk('a@t.ml')
        call_command('adjust_wallet', 'a@t.ml', '50', 'paiement Orange Money', stdout=StringIO())
        call_command('adjust_wallet', 'a@t.ml', '-20', 'erreur de saisie', stdout=StringIO())
        self.assertEqual(services.get_balance(u), 30)
        self.assertTrue(DCTransaction.objects.filter(description__contains='erreur de saisie', amount=-20).exists())
        with self.assertRaises(CommandError):
            call_command('adjust_wallet', 'a@t.ml', '-999', 'trop', stdout=StringIO())
        with self.assertRaises(CommandError):
            call_command('adjust_wallet', 'inconnu@t.ml', '5', 'x', stdout=StringIO())


@skipUnlessDBFeature('has_select_for_update')
class ConcurrencyTests(TransactionTestCase):
    """Ne s'exécute que sur PostgreSQL (SQLite ne verrouille pas les lignes) :
    20 achats simultanés avec un solde pour 5 seulement ne doivent en laisser passer que 5."""

    def test_parallel_purchases_never_overspend(self):
        buyer = mk('buyer@t.ml')
        services.credit(buyer, 50, K.RECHARGE)
        results = []

        def attempt(i):
            try:
                services.debit(buyer, 10, K.PURCHASE, idempotency_key=f'p:{i}')
                results.append('ok')
            except InsufficientFunds:
                results.append('refused')
            finally:
                connection.close()

        threads = [threading.Thread(target=attempt, args=(i,)) for i in range(20)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(results.count('ok'), 5)
        self.assertEqual(services.get_balance(buyer), 0)
