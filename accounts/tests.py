from django.test import TestCase
from django.urls import reverse

from accounts.models import ContributorProfile, User
from catalog.models import Country, GradeLevel


def make_user(email='awa@test.ml', **kw):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name='Awa', last_name='Traoré', **kw)


class UserModelTests(TestCase):
    def test_email_is_normalized_and_unique_login(self):
        u = User.objects.create_user(email='Awa@Test.ML', password='x' * 10, first_name='A', last_name='B')
        self.assertEqual(u.email, 'awa@test.ml')

    def test_superuser_flags(self):
        u = User.objects.create_superuser(email='root@test.ml', password='x' * 10, first_name='R', last_name='T')
        self.assertTrue(u.is_staff and u.is_superuser)

    def test_is_contributor_is_a_property_and_respects_active_flag(self):
        u = make_user()
        self.assertIs(u.is_contributor, False)
        profile = ContributorProfile.objects.create(user=u)
        u = User.objects.get(pk=u.pk)
        self.assertIs(u.is_contributor, True)
        profile.is_active = False
        profile.save()
        self.assertIs(User.objects.get(pk=u.pk).is_contributor, False)

    def test_can_manage_catalog_for_staff_and_contributors_only(self):
        self.assertFalse(make_user('a@t.ml').can_manage_catalog)
        staff = make_user('b@t.ml', is_staff=True)
        self.assertTrue(staff.can_manage_catalog)


class AuthFlowTests(TestCase):
    def test_register_creates_user_and_logs_in(self):
        ml = Country.objects.get(code='ML')
        level = GradeLevel.objects.get(name='Terminale')
        r = self.client.post(reverse('accounts:register'), {
            'first_name': 'Awa', 'last_name': 'Traoré', 'email': 'Awa@Test.ml',
            'country': ml.pk, 'grade_level': level.pk, 'accept_terms': 'on',
            'password1': 'Un-mot-de-passe-9', 'password2': 'Un-mot-de-passe-9'})
        self.assertRedirects(r, reverse('accounts:accueil'))
        user = User.objects.get(email='awa@test.ml')
        self.assertEqual(user.country, ml)
        self.assertEqual(self.client.get(reverse('accounts:accueil')).status_code, 200)

    def test_register_requires_terms(self):
        level = GradeLevel.objects.get(name='Terminale')
        r = self.client.post(reverse('accounts:register'), {
            'first_name': 'Awa', 'last_name': 'T', 'email': 'a@t.ml', 'grade_level': level.pk,
            'password1': 'Un-mot-de-passe-9', 'password2': 'Un-mot-de-passe-9'})
        self.assertContains(r, 'Accepte les conditions')
        self.assertFalse(User.objects.filter(email='a@t.ml').exists())

    def test_register_with_promo_code_credits_dc(self):
        from promo.models import PromoCode
        from wallet.services import get_balance as balance
        PromoCode.objects.create(code='BIENVENUE', kind=PromoCode.Kind.DC, value=20, max_uses=10)
        level = GradeLevel.objects.get(name='Terminale')
        self.client.post(reverse('accounts:register'), {
            'first_name': 'Awa', 'last_name': 'T', 'email': 'a@t.ml', 'grade_level': level.pk, 'accept_terms': 'on',
            'promo_code': 'bienvenue', 'password1': 'Un-mot-de-passe-9', 'password2': 'Un-mot-de-passe-9'})
        self.assertEqual(balance(User.objects.get(email='a@t.ml')), 20)

    def test_register_rejects_duplicate_email_case_insensitive(self):
        make_user('awa@test.ml')
        r = self.client.post(reverse('accounts:register'), {
            'first_name': 'X', 'last_name': 'Y', 'email': 'AWA@test.ml',
            'password1': 'Un-mot-de-passe-9', 'password2': 'Un-mot-de-passe-9'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'existe déjà')
        self.assertEqual(User.objects.count(), 1)

    def test_register_rejects_weak_or_mismatched_password(self):
        base = {'first_name': 'X', 'last_name': 'Y', 'email': 'x@test.ml'}
        r = self.client.post(reverse('accounts:register'), {**base, 'password1': '12345678', 'password2': '12345678'})
        self.assertEqual(User.objects.count(), 0)
        r = self.client.post(reverse('accounts:register'), {**base, 'password1': 'Un-mot-de-passe-9', 'password2': 'autre-chose-9'})
        self.assertContains(r, 'ne correspondent pas')
        self.assertEqual(User.objects.count(), 0)

    def test_login_with_email_and_wrong_password(self):
        make_user()
        ok = self.client.post(reverse('accounts:login'), {'username': 'awa@test.ml', 'password': 'Secret-pass-123'})
        self.assertRedirects(ok, reverse('accounts:accueil'))
        self.client.logout()
        bad = self.client.post(reverse('accounts:login'), {'username': 'awa@test.ml', 'password': 'nope'})
        self.assertContains(bad, 'incorrect')

    def test_private_pages_require_login(self):
        for name in ('accounts:accueil', 'accounts:profile', 'catalog:catalogue'):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn(reverse('accounts:login'), r['Location'])

    def test_logout_requires_post(self):
        make_user()
        self.client.login(username='awa@test.ml', password='Secret-pass-123')
        self.assertEqual(self.client.get(reverse('accounts:logout')).status_code, 405)
        self.client.post(reverse('accounts:logout'))
        self.assertEqual(self.client.get(reverse('accounts:accueil')).status_code, 302)

    def test_profile_update(self):
        user = make_user()
        self.client.force_login(user)
        r = self.client.post(reverse('accounts:profile'), {'first_name': 'Awa', 'last_name': 'Keita',
                                                           'phone_number': ''})
        self.assertRedirects(r, reverse('accounts:profile'))
        user.refresh_from_db()
        self.assertEqual(user.last_name, 'Keita')
