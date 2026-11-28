from django.contrib.admin.sites import site as admin_site
from django.test import TestCase
from django.urls import reverse

from accounts.models import ContributorProfile, User
from catalog.models import GradeLevel, Subject, Track
from content.forms import ContentForm
from content.models import Content
from content.quick import detect_chapter_number
from content.sitemaps import ChapterSitemap
from exams.admin import merge_chapters
from exams.models import Chapter, Exam


def mk(email):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name='A', last_name='B')


class ChapterModelTests(TestCase):
    def setUp(self):
        self.sub = Subject.objects.create(name='Pharmaco')
        self.grade = GradeLevel.objects.create(name='3e année', track=Track.objects.create(name='Médecine'), order=3)

    def test_parse_name(self):
        self.assertEqual(Chapter.parse_name('Chapitre 3 - Antibiotiques'), (3, 'Antibiotiques'))
        self.assertEqual(Chapter.parse_name('3. Antibiotiques'), (3, 'Antibiotiques'))
        self.assertEqual(Chapter.parse_name('Antibiotiques'), (0, 'Antibiotiques'))
        self.assertEqual(Chapter.parse_name('Chapitre 3'), (3, 'Chapitre 3'))

    def test_get_or_create_dedupes_name_and_number(self):
        a = Chapter.get_or_create_for(self.sub, 'Chapitre 3 - Antibiotiques', grade=self.grade)
        b = Chapter.get_or_create_for(self.sub, 'antibiotiques', grade=self.grade)
        c = Chapter.get_or_create_for(self.sub, 'Chapitre 3', grade=self.grade)
        self.assertEqual(a.pk, b.pk)
        self.assertEqual(a.pk, c.pk)
        self.assertEqual(Chapter.objects.count(), 1)
        self.assertEqual(a.number, 3)
        self.assertIsNone(Chapter.get_or_create_for(self.sub, '  ', grade=self.grade))

    def test_other_grade_is_other_chapter(self):
        other = GradeLevel.objects.create(name='4e année', order=4)
        a = Chapter.get_or_create_for(self.sub, 'Antibiotiques', grade=self.grade)
        b = Chapter.get_or_create_for(self.sub, 'Antibiotiques', grade=other)
        self.assertNotEqual(a.pk, b.pk)

    def test_detect_number_in_filename(self):
        self.assertEqual(detect_chapter_number('Chapitre 3 antibio.pdf'), 3)
        self.assertEqual(detect_chapter_number('chap_12_x.pdf'), 12)
        self.assertEqual(detect_chapter_number('ch7.pdf'), 7)
        self.assertEqual(detect_chapter_number('Pharmaco 2023.pdf'), 0)


class ChapterFlowTests(TestCase):
    def setUp(self):
        self.p1, self.p2 = mk('p1@t.ml'), mk('p2@t.ml')
        for u in (self.p1, self.p2):
            ContributorProfile.objects.create(user=u)
        self.sub = Subject.objects.create(name='Pharmaco')
        self.grade = GradeLevel.objects.create(name='3e année', track=Track.objects.create(name='Médecine'), order=3)
        self.client.force_login(mk('s@t.ml'))

    def lesson(self, author, title, chapter, status='published', kind='course'):
        c = Content.objects.create(kind=kind, title=title, subject=self.sub, author=author, body='x', status=status,
                                   grade_level=self.grade, chapter=Chapter.get_or_create_for(self.sub, chapter, grade=self.grade))
        return c

    def test_two_professors_same_chapter(self):
        a = self.lesson(self.p1, 'Antibio par Pr A', 'Chapitre 2 - Antibiotiques')
        b = self.lesson(self.p2, 'Antibio par Pr B', 'antibiotiques')
        self.assertEqual(a.chapter_id, b.chapter_id)
        page = self.client.get(a.chapter.get_absolute_url()).content.decode()
        self.assertIn('Antibio par Pr A', page)
        self.assertIn('Antibio par Pr B', page)

    def test_empty_chapter_is_404_and_draft_hidden(self):
        d = self.lesson(self.p1, 'Brouillon', 'Chapitre 1 - Vide', status='draft')
        self.assertEqual(self.client.get(d.chapter.get_absolute_url()).status_code, 404)

    def test_prev_next(self):
        c1 = self.lesson(self.p1, 'L1', 'Chapitre 1 - Un')
        c2 = self.lesson(self.p1, 'L2', 'Chapitre 2 - Deux')
        c3 = self.lesson(self.p1, 'L3', 'Chapitre 3 - Trois')
        page = self.client.get(c2.chapter.get_absolute_url()).content.decode()
        self.assertIn(c1.chapter.get_absolute_url(), page)
        self.assertIn(c3.chapter.get_absolute_url(), page)

    def test_course_without_chapter_gets_own_and_td_inherits(self):
        c = Content.objects.create(kind='course', title='Diurétiques', subject=self.sub, author=self.p1, body='x', grade_level=self.grade)
        td = Content.objects.create(kind='td', title='TD diurétiques', subject=self.sub, author=self.p1, body='x', grade_level=self.grade, course=c)
        self.assertEqual(c.chapter.name, 'Diurétiques')
        self.assertEqual(td.chapter_id, c.chapter_id)

    def test_exam_inherits_course_chapter(self):
        c = self.lesson(self.p1, 'Cours', 'Chapitre 4 - Quatre')
        e = Exam.objects.create(title='QCM', subject=self.sub, author=self.p1, course=c, grade_level=self.grade)
        self.assertEqual(e.chapter_id, c.chapter_id)

    def test_form_summary_needs_chapter_or_course(self):
        f = ContentForm({'title': 'R', 'subject': self.sub.pk, 'grade_level': self.grade.pk, 'body': 'texte', 'price_dc': 0},
                        kind='summary', author=self.p1)
        self.assertFalse(f.is_valid())
        self.assertIn('chapter_name', f.errors)
        f = ContentForm({'title': 'R', 'subject': self.sub.pk, 'grade_level': self.grade.pk, 'body': 'texte', 'price_dc': 0,
                         'chapter_name': 'Chapitre 5 - Cinq'}, kind='summary', author=self.p1)
        self.assertTrue(f.is_valid(), f.errors)
        obj = f.save()
        self.assertEqual(obj.chapter.number, 5)

    def test_chapters_json_and_prefill(self):
        ch = Chapter.get_or_create_for(self.sub, 'Chapitre 1 - Un', grade=self.grade)
        self.client.force_login(self.p1)
        r = self.client.get(reverse('content:chapters_json'), {'matiere': self.sub.pk, 'classe': self.grade.pk})
        self.assertEqual(r.status_code, 200)
        self.assertIn(ch.label, r.content.decode())
        form = self.client.get(reverse('content:create', args=['summary']), {'chapitre': ch.pk}).content.decode()
        self.assertIn(ch.label, form)

    def test_sitemap_lists_only_published_chapters(self):
        a = self.lesson(self.p1, 'L', 'Chapitre 1 - Visible')
        self.lesson(self.p1, 'D', 'Chapitre 2 - Caché', status='draft')
        self.assertEqual(list(ChapterSitemap().items()), [a.chapter])

    def test_admin_merge_moves_everything(self):
        a = self.lesson(self.p1, 'L1', 'Antibiotiques')
        b = self.lesson(self.p2, 'L2', 'Antibiotiques (doublon)')
        target = merge_chapters([b.chapter, a.chapter])
        self.assertEqual(target.pk, a.chapter_id)
        b.refresh_from_db()
        self.assertEqual(b.chapter_id, a.chapter_id)
        self.assertEqual(Chapter.objects.count(), 1)

    def test_chapter_registered_in_admin(self):
        self.assertIn(Chapter, admin_site._registry)


class AddFlowTests(TestCase):
    def setUp(self):
        self.p = mk('addp@t.ml')
        ContributorProfile.objects.create(user=self.p)
        self.sub = Subject.objects.create(name='Pharmaco')
        self.grade = GradeLevel.objects.create(name='3e année', track=Track.objects.create(name='Médecine'), order=3)
        self.client.force_login(self.p)

    def test_step_one_creates_chapter_and_shows_choices(self):
        r = self.client.post(reverse('content:add'), {'subject': self.sub.pk, 'grade_level': self.grade.pk, 'chapter_name': 'Chapitre 4 - Antibiotiques'})
        self.assertEqual(r.status_code, 302)
        ch = Chapter.objects.get()
        page = self.client.get(r['Location']).content.decode()
        self.assertIn('Chapitre 4 : Antibiotiques', page)
        self.assertIn(f'?chapitre={ch.pk}', page)

    def test_context_remembered_for_next_form(self):
        self.client.post(reverse('content:add'), {'subject': self.sub.pk, 'grade_level': self.grade.pk, 'chapter_name': 'Chapitre 4 - Antibiotiques'})
        form = self.client.get(reverse('content:create', args=['td'])).content.decode()
        self.assertIn('Chapitre 4 : Antibiotiques', form)
        # sans paramètre, la page Ajouter reprend directement le dernier chapitre
        page = self.client.get(reverse('content:add')).content.decode()
        self.assertIn('Tu ajoutes dans', page)
        self.assertIn('Changer de chapitre', page)

    def test_chapter_page_checklist_for_contributor(self):
        c = Content.objects.create(kind='course', title='Cours', subject=self.sub, author=self.p, body='x', status='published', grade_level=self.grade)
        page = self.client.get(c.chapter.get_absolute_url()).content.decode()
        self.assertIn('Il manque encore', page)
        self.assertIn('+ Un TD', page)
        self.assertNotIn('+ Une leçon', page)


class AppearanceTests(TestCase):
    def test_colors_and_home_image(self):
        import io
        from PIL import Image
        from core.models import HomeImage, Theme
        from django.core.files.uploadedfile import SimpleUploadedFile
        site = Theme.site_theme()
        site.dark = {'accent': '#ABCDEF'}
        site.save()
        self.assertIn('--gold:#ABCDEF', self.client.get('/').content.decode())
        buf = io.BytesIO(); Image.new('RGB', (2000, 1200), 'red').save(buf, 'PNG')
        img = HomeImage(slot='group', alt='Test')
        img.set_image(SimpleUploadedFile('x.png', buf.getvalue()))
        img.save()
        page = self.client.get('/').content.decode()
        self.assertIn('/img/accueil/group/?v=', page)
        r = self.client.get('/img/accueil/group/')
        self.assertEqual(r['Content-Type'], 'image/webp')
        self.assertEqual(Image.open(io.BytesIO(r.content)).size[0], 1400)
        self.assertEqual(self.client.get('/img/accueil/hero/').status_code, 404)


class AppearanceAdminTests(TestCase):
    def test_admin_pages_open_and_upload(self):
        import io
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from core.models import HomeImage
        admin = User.objects.create_superuser(email='root@t.ml', password='Secret-pass-123')
        self.client.force_login(admin)
        r = self.client.get(reverse('admin:core_theme_changelist'), follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get(reverse('admin:core_homeimage_add')).status_code, 200)
        buf = io.BytesIO(); Image.new('RGB', (300, 200), 'blue').save(buf, 'PNG')
        r = self.client.post(reverse('admin:core_homeimage_add'), {'slot': 'hero', 'alt': 'Photo', 'image': SimpleUploadedFile('a.png', buf.getvalue(), 'image/png')})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(bytes(HomeImage.objects.get(slot='hero').data))


class PhotosToPdfTests(TestCase):
    def setUp(self):
        self.p = mk('ph@t.ml')
        ContributorProfile.objects.create(user=self.p)
        self.sub = Subject.objects.create(name='Pharmaco')
        self.grade = GradeLevel.objects.create(name='3e année', order=3)

    def photo(self, name, color):
        import io
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        buf = io.BytesIO(); Image.new('RGB', (900, 1200), color).save(buf, 'JPEG')
        return SimpleUploadedFile(name, buf.getvalue(), 'image/jpeg')

    def test_three_photos_become_one_pdf_of_three_pages(self):
        import pymupdf as fitz
        data = {'title': 'TD photo', 'subject': self.sub.pk, 'grade_level': self.grade.pk, 'chapter_name': 'Chapitre 1 - Un', 'price_dc': 0}
        files = {'photos': [self.photo('a.jpg', 'red'), self.photo('b.jpg', 'green'), self.photo('c.jpg', 'blue')]}
        f = ContentForm(data, files, kind='td', author=self.p)
        self.assertTrue(f.is_valid(), f.errors)
        obj = f.save()
        try:
            self.assertTrue(obj.file.name.endswith('.pdf'))
            self.assertEqual(len(fitz.open(obj.file.path)), 3)
        finally:
            obj.file.delete(save=False)

    def test_file_and_photos_together_is_refused(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        data = {'title': 'TD', 'subject': self.sub.pk, 'grade_level': self.grade.pk, 'chapter_name': 'C', 'price_dc': 0}
        f = ContentForm(data, {'photos': [self.photo('a.jpg', 'red')], 'file': SimpleUploadedFile('x.pdf', b'%PDF-1.4\n%%EOF', 'application/pdf')}, kind='td', author=self.p)
        self.assertFalse(f.is_valid())
        self.assertIn('photos', f.errors)

    def test_non_image_in_photos_refused(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        data = {'title': 'TD', 'subject': self.sub.pk, 'grade_level': self.grade.pk, 'chapter_name': 'C', 'price_dc': 0}
        f = ContentForm(data, {'photos': [SimpleUploadedFile('x.pdf', b'%PDF-1.4', 'application/pdf')]}, kind='td', author=self.p)
        self.assertFalse(f.is_valid())

    def test_http_post_with_two_photos(self):
        self.client.force_login(self.p)
        r = self.client.post(reverse('content:create', args=['td']), {
            'title': 'TD HTTP', 'subject': self.sub.pk, 'grade_level': self.grade.pk, 'chapter_name': 'Chapitre 2 - Deux', 'price_dc': 0,
            'photos': [self.photo('1.jpg', 'red'), self.photo('2.jpg', 'blue')]})
        self.assertEqual(r.status_code, 302)
        obj = Content.objects.get(title='TD HTTP')
        try:
            self.assertTrue(obj.file.name.endswith('.pdf'))
        finally:
            obj.file.delete(save=False)
