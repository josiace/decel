from django.test import TestCase
from django.urls import reverse

from accounts.models import ContributorProfile, User
from catalog.models import Country, GradeLevel, Subject, Track


def user(email, **kw):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name='A', last_name='B', **kw)


class SeedTests(TestCase):
    def test_default_countries_and_levels_exist_but_no_subjects(self):
        self.assertTrue(Country.objects.filter(code='ML', name='Mali').exists())
        self.assertTrue(GradeLevel.objects.filter(name='Terminale').exists())
        self.assertEqual(Subject.objects.count(), 0)


class CatalogueAccessTests(TestCase):
    def test_student_is_refused(self):
        self.client.force_login(user('eleve@t.ml'))
        r = self.client.get(reverse('catalog:catalogue'))
        self.assertRedirects(r, reverse('accounts:accueil'))
        self.client.post(reverse('catalog:catalogue'), {'kind': 'subject', 'name': 'Chimie'})
        self.assertEqual(Subject.objects.count(), 0)

    def test_inactive_contributor_is_refused(self):
        u = user('c@t.ml')
        ContributorProfile.objects.create(user=u, is_active=False)
        self.client.force_login(User.objects.get(pk=u.pk))
        self.client.post(reverse('catalog:catalogue'), {'kind': 'subject', 'name': 'Chimie'})
        self.assertEqual(Subject.objects.count(), 0)


class CatalogueCreateTests(TestCase):
    def setUp(self):
        u = user('contrib@t.ml')
        ContributorProfile.objects.create(user=u)
        self.contrib = User.objects.get(pk=u.pk)
        self.client.force_login(self.contrib)
        self.url = reverse('catalog:catalogue')

    def test_create_subject_country_level(self):
        self.client.post(self.url, {'kind': 'subject', 'name': 'Biochimie', 'icon': '🧪'})
        self.client.post(self.url, {'kind': 'country', 'name': 'Ghana', 'code': 'gha'})
        self.client.post(self.url, {'kind': 'grade', 'name': 'Prépa', 'order': 3})
        s = Subject.objects.get(name='Biochimie')
        self.assertEqual((s.slug, s.created_by), ('biochimie', self.contrib))
        self.assertEqual(Country.objects.get(name='Ghana').code, 'GHA')
        self.assertTrue(GradeLevel.objects.filter(name='Prépa', order=3).exists())

    def test_duplicates_are_refused_ignoring_case(self):
        self.client.post(self.url, {'kind': 'subject', 'name': 'Biochimie'})
        r = self.client.post(self.url, {'kind': 'subject', 'name': 'biochimie'})
        self.assertContains(r, 'existe déjà')
        self.assertEqual(Subject.objects.count(), 1)
        r = self.client.post(self.url, {'kind': 'country', 'name': 'Autre pays', 'code': 'ml'})
        self.assertContains(r, 'déjà utilisé')

    def test_slug_collision_gets_suffix(self):
        Subject.objects.create(name='Maths et Physique')
        s = Subject.objects.create(name='Maths-et-Physique!')
        self.assertEqual(s.slug, 'maths-et-physique-2')

    def test_next_redirect_only_to_same_site(self):
        r = self.client.post(self.url, {'kind': 'subject', 'name': 'Anatomie', 'next': '/profil/'})
        self.assertRedirects(r, '/profil/')
        r = self.client.post(self.url, {'kind': 'subject', 'name': 'Histologie', 'next': 'https://evil.example/x'})
        self.assertRedirects(r, self.url)

    def test_created_items_show_in_register_form(self):
        self.client.post(self.url, {'kind': 'country', 'name': 'Ghana', 'code': 'GHA'})
        self.client.logout()
        self.assertContains(self.client.get(reverse('accounts:register')), 'Ghana')

    def test_inactive_items_hidden_from_forms(self):
        Country.objects.filter(code='FR').update(is_active=False)
        self.client.logout()
        self.assertNotContains(self.client.get(reverse('accounts:register')), '>France<')


class ContributorCreatesTrackAndGradeTests(TestCase):
    def test_contributor_can_create_track_then_grade(self):
        from accounts.models import ContributorProfile, User
        u = User.objects.create_user('contrib-cat@t.ml', 'Secret-pass-123', first_name='C', last_name='C')
        ContributorProfile.objects.create(user=u)
        self.client.login(username=u.email, password='Secret-pass-123')
        self.client.post('/catalogue/', {'kind': 'track', 'name': 'Odontologie', 'order': 3})
        t = Track.objects.get(name='Odontologie')
        self.assertEqual(t.created_by, u)
        self.client.post('/catalogue/', {'kind': 'grade', 'track': t.pk, 'name': '1re année', 'order': 1})
        self.assertTrue(GradeLevel.objects.filter(track=t, name='1re année', created_by=u).exists())

    def test_plain_student_cannot(self):
        from accounts.models import User
        u = User.objects.create_user('eleve-cat@t.ml', 'Secret-pass-123', first_name='E', last_name='E')
        self.client.login(username=u.email, password='Secret-pass-123')
        self.client.post('/catalogue/', {'kind': 'track', 'name': 'Interdit', 'order': 0})
        self.assertFalse(Track.objects.filter(name='Interdit').exists())
