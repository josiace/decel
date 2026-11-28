from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from accounts.models import ContributorProfile, User
from catalog.models import GradeLevel, Subject, Track
from content.forms import ContentForm
from content.models import Content
from content.video import parse_youtube

VID = 'dQw4w9WgXcQ'


class ParseTests(TestCase):
    def test_accepted_forms(self):
        for url in (f'https://www.youtube.com/watch?v={VID}', f'https://youtu.be/{VID}?t=30', f'https://m.youtube.com/watch?v={VID}&list=PL1',
                    f'https://www.youtube.com/shorts/{VID}', f'https://www.youtube.com/embed/{VID}', f'youtube.com/watch?v={VID}',
                    f'https://www.youtube-nocookie.com/embed/{VID}'):
            self.assertEqual(parse_youtube(url), VID, url)

    def test_rejected(self):
        for url in ('', 'https://vimeo.com/123456789', 'https://evil.com/watch?v=' + VID, 'https://www.youtube.com/watch?v=court',
                    'https://www.youtube.com/', 'javascript:alert(1)', 'https://youtube.com.evil.com/watch?v=' + VID):
            self.assertIsNone(parse_youtube(url), url)


class VideoTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(email='a@t.ml', password='Secret-pass-123', first_name='Awa', last_name='B')
        ContributorProfile.objects.create(user=self.author, is_trusted=True)
        self.track = Track.objects.create(name='Médecine')
        self.grade = GradeLevel.objects.create(name='3e année', track=self.track)
        self.sub = Subject.objects.create(name='Pharmaco')
        self.course = Content.objects.create(kind='course', title='Cours A', subject=self.sub, author=self.author, body='x', status='published', grade_level=self.grade)

    def video(self, **kw):
        kw.setdefault('status', 'published')
        return Content.objects.create(kind='video', title='Explication', subject=self.sub, author=self.author, youtube_id=VID,
                                      channel_name='Dr Test', grade_level=self.grade, course=self.course, **kw)

    def form(self, url, **extra):
        data = {'title': 'Explication', 'subject': self.sub.pk, 'grade_level': self.grade.pk, 'video_url': url, 'channel_name': 'Dr Test'}
        data.update(extra)
        return ContentForm(data, kind=Content.Kind.VIDEO, author=self.author)

    def test_video_must_be_free(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.video(price_dc=5)

    def test_form_extracts_id_and_is_free(self):
        f = self.form(f'https://youtu.be/{VID}')
        self.assertTrue(f.is_valid(), f.errors)
        obj = f.save()
        self.assertEqual((obj.youtube_id, obj.price_dc, obj.kind), (VID, 0, 'video'))
        self.assertTrue(obj.has_material)

    def test_form_rejects_non_youtube(self):
        self.assertFalse(self.form('https://vimeo.com/1234567').is_valid())

    def test_anonymous_can_watch_and_page_has_player_and_jsonld(self):
        v = self.video()
        r = self.client.get(v.get_absolute_url())
        self.assertContains(r, 'video-box')
        self.assertContains(r, f'https://i.ytimg.com/vi/{VID}/hqdefault.jpg')
        self.assertContains(r, 'VideoObject')
        self.assertContains(r, 'youtube-nocookie.com/embed/' + VID)
        self.assertContains(r, 'Dr Test')
        self.assertNotContains(r, 'Lire maintenant')

    def test_draft_video_hidden_from_public(self):
        v = self.video(status='draft')
        self.assertEqual(self.client.get(v.get_absolute_url()).status_code, 404)

    def test_course_and_hub_list_the_video(self):
        v = self.video()
        self.assertContains(self.client.get(self.course.get_absolute_url()), 'Vidéos du cours')
        page = self.client.get(self.course.chapter.get_absolute_url())
        self.assertContains(page, v.title)
        self.assertContains(page, 'k-video')
        hub = self.client.get(reverse('content:hub', args=[self.grade.pk, self.grade.slug, self.sub.slug]))
        self.assertContains(hub, self.course.chapter.get_absolute_url())

    def test_empty_video_cannot_be_published(self):
        from core import moderation
        v = Content.objects.create(kind='video', title='Vide', subject=self.sub, author=self.author, status='draft')
        with self.assertRaises(moderation.ModerationError):
            moderation.check_ready(v)

    def test_create_page_opens(self):
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(reverse('content:create', args=['video'])).status_code, 200)


class VideoEntryPointsTests(TestCase):
    def test_accueil_links_to_videos_and_creation(self):
        staff = User.objects.create_user(email='s@t.ml', password='Secret-pass-123', first_name='S', last_name='T', is_staff=True)
        self.client.force_login(staff)
        r = self.client.get('/accueil/')
        self.assertContains(r, '?type=video')
        self.assertContains(r, reverse('content:add'))  # la vidéo s'ajoute depuis le bouton unique « Ajouter »

    def test_type_video_filter_lists_only_videos(self):
        author = User.objects.create_user(email='a@t.ml', password='Secret-pass-123', first_name='A', last_name='B')
        sub = Subject.objects.create(name='Chimie')
        Content.objects.create(kind='video', title='Vidéo visible', subject=sub, author=author, youtube_id=VID, status='published')
        Content.objects.create(kind='course', title='Cours caché du filtre', subject=sub, author=author, body='x', status='published')
        r = self.client.get(reverse('content:list') + '?type=video')
        self.assertContains(r, 'Vidéo visible')
        self.assertNotContains(r, 'Cours caché du filtre')
