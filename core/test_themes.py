from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core import themes
from core.models import Theme, site_css


def make_user(email='eleve@t.ml'):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name='Awa', last_name='Keita')


class ThemeRulesTests(TestCase):
    def test_default_palettes_are_readable(self):
        for mode in ('light', 'dark'):
            self.assertEqual(themes.check_contrast(themes.DEFAULTS[mode], mode), [])

    def test_unreadable_text_is_detected(self):
        bad = dict(themes.DEFAULTS['light'], text='#F4F6FF')
        self.assertTrue(themes.check_contrast(bad, 'light'))

    def test_only_valid_hex_reaches_css(self):
        css = themes.build_css({'accent': 'red;}</style><script>alert(1)</script>', 'bg': '#112233'}, {})
        self.assertNotIn('<script>', css)
        self.assertIn('--bg:#112233', css)
        self.assertIn('[data-theme="dark"]', css)

    def test_seeded_themes_exist_and_are_readable(self):
        self.assertEqual(Theme.objects.filter(is_default=True).count(), 1)
        for t in Theme.objects.all():
            for mode in ('light', 'dark'):
                self.assertEqual(themes.check_contrast(t.values(mode), mode), [], (t.name, mode))

    def test_single_default_and_default_cannot_be_deleted(self):
        other = Theme.objects.filter(is_default=False).first()
        other.is_default = True
        other.save()
        self.assertEqual(Theme.objects.filter(is_default=True).count(), 1)
        self.assertTrue(Theme.objects.get(pk=other.pk).is_default)
        other.delete()
        self.assertTrue(Theme.objects.filter(pk=other.pk).exists())


class ThemeAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(email='root@t.ml', password='Secret-pass-123')
        self.client.force_login(self.admin)

    def _post_data(self, theme, **over):
        data = {'name': theme.name, 'is_selectable': 'on'}
        if theme.is_default:
            data['is_default'] = 'on'
        for key, *_ in themes.TOKENS:
            for mode in ('light', 'dark'):
                data[f'{mode[0]}_{key}'] = theme.values(mode)[key]
        data.update(over)
        return data

    def test_form_opens_with_preview_and_color_pickers(self):
        t = Theme.site_theme()
        page = self.client.get(reverse('admin:core_theme_change', args=[t.pk])).content.decode()
        self.assertIn('type="color"', page)
        self.assertIn('id="tp-dark"', page)

    def test_admin_changes_a_color_and_site_follows(self):
        t = Theme.site_theme()
        r = self.client.post(reverse('admin:core_theme_change', args=[t.pk]), self._post_data(t, l_bg='#FAFAFA'))
        self.assertEqual(r.status_code, 302)
        self.client.logout()
        self.assertIn('--bg:#FAFAFA', self.client.get('/').content.decode())

    def test_unreadable_combination_is_saved_with_a_warning(self):
        t = Theme.site_theme()
        r = self.client.post(reverse('admin:core_theme_change', args=[t.pk]), self._post_data(t, d_text='#080D29'), follow=True)
        self.assertContains(r, 'difficiles à lire')   # prévenu, mais pas refusé
        t.refresh_from_db()
        self.assertEqual(t.dark.get('text'), '#080D29')

    def test_reset_action(self):
        t = Theme.site_theme()
        t.light = {'bg': '#FAFAFA'}
        t.save()
        self.client.post(reverse('admin:core_theme_changelist'), {'action': 'reset_to_original', '_selected_action': [t.pk]})
        t.refresh_from_db()
        self.assertEqual(t.light, {})


class SubscriberAppearanceTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)
        self.ocean = Theme.objects.get(name='Océan')

    def _post(self, **over):
        data = {'theme': 'light', 'theme_choice': str(self.ocean.pk), 'accent_color': '#D9480F'}
        data.update(over)
        return self.client.post(reverse('accounts:appearance'), data)

    def test_page_opens_for_everyone(self):
        r = self.client.get(reverse('accounts:appearance'))
        self.assertContains(r, 'réservés aux abonnés')

    def test_non_subscriber_can_only_change_mode(self):
        with mock.patch('billing.services.is_subscriber', return_value=False):
            self._post()
        self.user.refresh_from_db()
        self.assertEqual(self.user.theme, 'light')
        self.assertIsNone(self.user.theme_choice)
        self.assertEqual(self.user.accent_color, '')

    def test_subscriber_saves_theme_and_accent_and_sees_them(self):
        with mock.patch('billing.services.is_subscriber', return_value=True):
            self.assertEqual(self._post().status_code, 302)
            self.user.refresh_from_db()
            self.assertEqual((self.user.theme_choice_id, self.user.accent_color), (self.ocean.pk, '#D9480F'))
            page = self.client.get(reverse('accounts:accueil')).content.decode()
        self.assertIn('--gold:#D9480F', page)
        self.assertIn('--bg:#EEF7FB', page)  # fond clair du thème Océan

    def test_expired_subscription_falls_back_to_site_theme(self):
        self.user.theme_choice, self.user.accent_color = self.ocean, '#D9480F'
        self.user.save()
        with mock.patch('billing.services.is_subscriber', return_value=False):
            page = self.client.get(reverse('accounts:accueil')).content.decode()
        self.assertNotIn('--gold:#D9480F', page)
        self.assertNotIn('--bg:#EEF7FB', page)

    def test_any_accent_is_accepted_and_texts_stay_readable(self):
        with mock.patch('billing.services.is_subscriber', return_value=True):
            r = self._post(accent_color='#0A0F2B')  # presque identique au fond sombre : accepté quand même
            self.assertEqual(r.status_code, 302)
            self.user.refresh_from_db()
            self.assertEqual(self.user.accent_color, '#0A0F2B')
            page = self.client.get(reverse('accounts:accueil')).content.decode()
        self.assertIn('--gold:#0A0F2B', page)   # la couleur choisie est utilisée telle quelle
        self.assertGreaterEqual(themes.contrast(themes.readable_on('#0A0F2B', '#080D28'), '#080D28'), 4.5)   # le texte coloré, lui, reste lisible

    def test_readable_on_keeps_good_colors_untouched(self):
        self.assertEqual(themes.readable_on('#FFFFFF', '#080D28'), '#FFFFFF')

    def test_content_type_colors_always_come_from_the_site_theme(self):
        site = Theme.site_theme()
        site.light = {'kind-td': '#AA5500'}
        site.save()
        self.ocean.light = dict(self.ocean.light, **{'kind-td': '#00AA55'})
        self.ocean.save()
        css = site_css(self.ocean)
        self.assertIn('--kc-td:#AA5500', css)
        self.assertNotIn('#00AA55', css)

    def test_unselectable_theme_is_ignored(self):
        self.ocean.is_selectable = False
        self.ocean.save()
        self.user.theme_choice = self.ocean
        self.user.save()
        with mock.patch('billing.services.is_subscriber', return_value=True):
            page = self.client.get(reverse('accounts:accueil')).content.decode()
        self.assertNotIn('--bg:#EEF7FB', page)
