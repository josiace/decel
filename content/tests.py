import shutil
import tempfile
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import ContributorProfile, User
from catalog.models import Subject
from wallet import services as wallet
from wallet.models import DCTransaction

from . import services
from .models import Completion, Content, Purchase, Review
from .signals import content_completed

TMP = tempfile.mkdtemp(prefix='decel-private-')
PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF'


def mk(email, **kw):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name=email.split('@')[0], last_name='X', **kw)


def contributor(email):
    u = mk(email)
    ContributorProfile.objects.create(user=u)
    return u


def pdf(name='c.pdf', data=PDF):
    return SimpleUploadedFile(name, data, content_type='application/pdf')


def png_bytes():
    buf = BytesIO()
    Image.new('RGB', (20, 20), 'red').save(buf, 'PNG')
    return buf.getvalue()


@override_settings(PRIVATE_MEDIA_ROOT=TMP)
class Base(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        self.subject = Subject.objects.create(name='Anatomie')
        self.author = contributor('auteur@t.ml')
        self.student = mk('eleve@t.ml')

    def content(self, price=0, status=Content.Status.PUBLISHED, kind='course', author=None, **kw):
        c = Content.objects.create(kind=kind, title=kw.pop('title', 'Le cœur'), subject=self.subject,
                                   author=author or self.author, price_dc=price, status=status,
                                   file=pdf(), **kw)
        return c


class AccessRulesTests(Base):
    def test_matrix(self):
        free, paid = self.content(0), self.content(50)
        draft = self.content(0, status='draft')
        archived = self.content(50, status='archived')
        anon = type('A', (), {'is_authenticated': False})()
        staff = mk('s@t.ml', is_staff=True)
        can = services.can_access
        self.assertFalse(can(anon, free))
        self.assertTrue(can(self.student, free))
        self.assertFalse(can(self.student, paid))
        self.assertTrue(can(self.author, paid))
        self.assertTrue(can(staff, paid))
        self.assertFalse(can(self.student, draft))
        self.assertTrue(can(self.author, draft))
        self.assertFalse(can(self.student, archived))
        Purchase.objects.create(user=self.student, content=archived, price_paid=50)
        self.assertTrue(can(self.student, archived))

    def test_access_ids_matches_can_access(self):
        items = [self.content(0), self.content(50), self.content(50, status='archived')]
        Purchase.objects.create(user=self.student, content=items[1], price_paid=50)
        ids = services.access_ids(self.student, items)
        self.assertEqual(ids, {i.pk for i in items if services.can_access(self.student, i)})


class FileServingTests(Base):
    def test_anonymous_redirected_to_login(self):
        c = self.content(0)
        r = self.client.get(reverse('content:file', args=[c.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/connexion', r['Location'])

    def test_non_purchaser_gets_404(self):
        c = self.content(50)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse('content:file', args=[c.pk])).status_code, 404)

    def test_purchaser_gets_file_with_safe_headers(self):
        c = self.content(50)
        Purchase.objects.create(user=self.student, content=c, price_paid=50)
        self.client.force_login(self.student)
        r = self.client.get(reverse('content:file', args=[c.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'application/pdf')
        self.assertEqual(r['X-Content-Type-Options'], 'nosniff')
        self.assertIn('private', r['Cache-Control'])
        b''.join(r.streaming_content)

    def test_file_not_reachable_under_media_url(self):
        c = self.content(0)
        self.assertTrue(c.file.name)
        for prefix in ('/media/', '/private_media/', '/'):
            self.assertEqual(self.client.get(prefix + c.file.name).status_code, 404)


class PurchaseTests(Base):
    def test_purchase_debits_and_credits_seller_75_percent(self):
        c = self.content(100)
        wallet.credit(self.student, 500, DCTransaction.Kind.ADJUSTMENT)
        p, created = services.purchase(self.student, c)
        self.assertTrue(created)
        self.assertEqual(wallet.get_balance(self.student), 400)
        self.assertEqual(wallet.get_balance(self.author), 75)
        self.assertEqual(p.price_paid, 100)

    def test_double_purchase_is_charged_once(self):
        c = self.content(100)
        wallet.credit(self.student, 500, DCTransaction.Kind.ADJUSTMENT)
        services.purchase(self.student, c)
        _, created = services.purchase(self.student, c)
        self.assertFalse(created)
        self.assertEqual(wallet.get_balance(self.student), 400)
        self.assertEqual(Purchase.objects.count(), 1)

    def test_insufficient_funds(self):
        c = self.content(100)
        with self.assertRaises(services.ContentError):
            services.purchase(self.student, c)
        self.assertEqual(Purchase.objects.count(), 0)

    def test_cannot_buy_own_content(self):
        c = self.content(100)
        wallet.credit(self.author, 500, DCTransaction.Kind.ADJUSTMENT)
        with self.assertRaises(services.ContentError):
            services.purchase(self.author, c)
        self.assertEqual(wallet.get_balance(self.author), 500)

    def test_cannot_buy_unpublished_or_free(self):
        wallet.credit(self.student, 500, DCTransaction.Kind.ADJUSTMENT)
        for c in (self.content(100, status='draft'), self.content(100, status='archived'), self.content(0)):
            with self.assertRaises(services.ContentError):
                services.purchase(self.student, c)
        self.assertEqual(wallet.get_balance(self.student), 500)

    def test_price_change_does_not_affect_buyer(self):
        c = self.content(100)
        wallet.credit(self.student, 500, DCTransaction.Kind.ADJUSTMENT)
        services.purchase(self.student, c)
        c.price_dc = 900
        c.save()
        p = Purchase.objects.get()
        self.assertEqual(p.price_paid, 100)
        self.assertTrue(services.can_access(self.student, c))

    def test_purchase_via_view_is_post_only(self):
        c = self.content(10)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse('content:purchase', args=[c.pk])).status_code, 405)

    def test_purchase_view_flow(self):
        c = self.content(10)
        wallet.credit(self.student, 10, DCTransaction.Kind.ADJUSTMENT)
        self.client.force_login(self.student)
        r = self.client.post(reverse('content:purchase', args=[c.pk]))
        self.assertRedirects(r, c.get_absolute_url())
        self.assertEqual(wallet.get_balance(self.student), 0)

    def test_price_cap_enforced_by_database(self):
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError), transaction.atomic():
            Content.objects.filter(pk=self.content(1).pk).update(price_dc=10**7)


class CompletionAndReviewTests(Base):
    def test_completion_is_idempotent_and_signal_fires_once(self):
        c = self.content(0)
        calls = []
        content_completed.connect(lambda **kw: calls.append(kw), weak=False, dispatch_uid='t')
        try:
            self.assertTrue(services.mark_completed(self.student, c))
            self.assertFalse(services.mark_completed(self.student, c))
        finally:
            content_completed.disconnect(dispatch_uid='t')
        self.assertEqual(len(calls), 1)
        self.assertEqual(Completion.objects.count(), 1)

    def test_author_gets_nothing_for_own_content(self):
        self.assertFalse(services.mark_completed(self.author, self.content(0)))
        self.assertEqual(Completion.objects.count(), 0)

    def test_cannot_complete_without_access(self):
        with self.assertRaises(services.ContentError):
            services.mark_completed(self.student, self.content(50))

    def test_review_rules(self):
        c = self.content(0)
        services.save_review(self.student, c, 4, 'bien')
        services.save_review(self.student, c, 5, 'mieux')
        self.assertEqual(Review.objects.count(), 1)
        self.assertEqual(Review.objects.get().rating, 5)
        for bad in (0, 6, '3', None):
            with self.assertRaises(services.ContentError):
                services.save_review(self.student, c, bad)
        with self.assertRaises(services.ContentError):
            services.save_review(self.author, c, 5)
        with self.assertRaises(services.ContentError):
            services.save_review(mk('x@t.ml'), self.content(50), 5)

    def test_review_view_ignores_garbage_rating(self):
        c = self.content(0)
        self.client.force_login(self.student)
        self.client.post(reverse('content:review', args=[c.pk]), {'rating': 'abc'})
        self.assertEqual(Review.objects.count(), 0)


class PublicPagesTests(Base):
    def test_listing_filters_and_hides_drafts_and_corrections(self):
        pub = self.content(0, title='Visible')
        self.content(0, status='draft', title='Cache')
        self.content(0, status='archived', title='Archive')
        td = self.content(0, kind='td', title='Un TD')
        Content.objects.create(kind='correction', td=td, title='Corrige', subject=self.subject, author=self.author,
                               status='published', file=pdf())
        html = self.client.get(reverse('content:list'), {'tout': '1'}).content.decode()
        self.assertIn('Visible', html)
        self.assertIn('Un TD', html)
        for hidden in ('Cache', 'Archive', 'Corrige'):
            self.assertNotIn(f'>{hidden}<', html)
        paid = self.content(40, title='Cours onéreux')
        r = self.client.get(reverse('content:list'), {'prix': 'gratuit'}).content.decode()
        self.assertNotIn('Cours onéreux', r)
        r = self.client.get(reverse('content:list'), {'prix': 'payant'}).content.decode()
        self.assertIn('Cours onéreux', r)
        self.assertNotIn('Visible', r)
        r = self.client.get(reverse('content:list'), {'type': 'td'}).content.decode()
        self.assertIn('Un TD', r)
        self.assertNotIn('Visible', r)
        r = self.client.get(reverse('content:list'), {'q': 'visi'}).content.decode()
        self.assertIn('Visible', r)
        self.assertNotIn('Cours onéreux', r)
        self.assertEqual(pub.status, 'published')
        self.assertEqual(paid.price_dc, 40)

    def test_listing_survives_garbage_params(self):
        r = self.client.get(reverse('content:list'), {'matiere': "1'; DROP", 'page': 'zz', 'pays': '-1', 'niveau': ''})
        self.assertEqual(r.status_code, 200)

    def test_listing_filter_pages_are_noindex(self):
        r = self.client.get(reverse('content:list'), {'q': 'x'})
        self.assertContains(r, 'noindex')
        self.assertNotContains(self.client.get(reverse('content:list')), 'noindex')

    def test_slug_redirect_is_permanent(self):
        c = self.content(0)
        r = self.client.get(reverse('content:detail', args=[c.pk, 'mauvais-slug']))
        self.assertRedirects(r, c.get_absolute_url(), status_code=301)

    def test_draft_detail_is_404_for_others_ok_for_author(self):
        c = self.content(0, status='draft')
        self.assertEqual(self.client.get(c.get_absolute_url()).status_code, 404)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(c.get_absolute_url()).status_code, 404)
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(c.get_absolute_url()).status_code, 200)

    def test_detail_has_structured_data_and_buy_button(self):
        c = self.content(30)
        wallet.credit(self.student, 30, DCTransaction.Kind.ADJUSTMENT)
        self.client.force_login(self.student)
        html = self.client.get(c.get_absolute_url()).content.decode()
        self.assertIn('LearningResource', html)
        self.assertIn('Débloquer pour 30 DC', html)
        self.assertIn('rel="canonical"', html)

    def test_read_page_requires_access(self):
        c = self.content(30)
        self.client.force_login(self.student)
        self.assertRedirects(self.client.get(reverse('content:read', args=[c.pk])), c.get_absolute_url())

    def test_body_is_escaped(self):
        c = self.content(0, body='<script>alert(1)</script>', title='<b>x</b>')
        self.client.force_login(self.student)
        html = self.client.get(reverse('content:read', args=[c.pk])).content.decode()
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertNotIn('<b>x</b>', html)

    def test_sitemap_and_robots(self):
        from django.core.cache import cache
        cache.clear()  # le sitemap est mis en cache 1 h
        pub = self.content(0, title='Public')
        self.content(0, status='draft', title='Brouillon secret')
        self.content(0, status='archived', title='Archive secrete')
        xml = self.client.get('/sitemap.xml').content.decode()
        self.assertIn(f'/apprendre/{pub.pk}-', xml)
        self.assertEqual(xml.count('/apprendre/'), 3)  # la liste + le contenu publié + son chapitre
        self.assertIn('/apprendre/chapitre/', xml)
        robots = self.client.get('/robots.txt').content.decode()
        self.assertIn('Sitemap:', robots)
        self.assertIn('Disallow', robots)


class UploadValidationTests(Base):
    def post_new(self, upload, kind='course', **extra):
        self.client.force_login(self.author)
        data = {'title': 'Nouveau', 'subject': self.subject.pk, 'price_dc': 0, 'file': upload}
        data.update(extra)
        return self.client.post(reverse('content:create', args=[kind]), data)

    def test_valid_pdf_creates_draft(self):
        r = self.post_new(pdf('ok.pdf'))
        c = Content.objects.get(title='Nouveau')
        self.assertRedirects(r, reverse('content:edit', args=[c.pk]))
        self.assertEqual((c.status, c.author, c.kind), ('draft', self.author, 'course'))

    def test_fake_pdf_refused(self):
        self.post_new(pdf('evil.pdf', b'<html><script>x</script></html>'))
        self.assertFalse(Content.objects.filter(title='Nouveau').exists())

    def test_bad_extension_refused(self):
        for name in ('x.exe', 'x.html', 'x.svg', 'x.php', 'x.pdf.exe'):
            self.post_new(SimpleUploadedFile(name, PDF))
        self.assertFalse(Content.objects.filter(title='Nouveau').exists())

    def test_fake_image_refused_and_real_image_ok(self):
        self.post_new(SimpleUploadedFile('a.png', b'not an image at all'))
        self.assertFalse(Content.objects.filter(title='Nouveau').exists())
        self.post_new(SimpleUploadedFile('a.png', png_bytes(), content_type='image/png'))
        c = Content.objects.get(title='Nouveau')
        self.assertEqual(c.file_type, 'image')

    @override_settings(MAX_UPLOAD_MB=0)
    def test_oversized_refused(self):
        self.post_new(pdf())
        self.assertFalse(Content.objects.filter(title='Nouveau').exists())

    def test_negative_or_huge_price_refused(self):
        for price in (-1, 100001):
            self.post_new(pdf(), price_dc=price)
        self.assertFalse(Content.objects.filter(title='Nouveau').exists())


class ContributorPermissionTests(Base):
    def test_student_cannot_create_or_list(self):
        self.client.force_login(self.student)
        for name, args in (('mine', []), ('create', ['course'])):
            self.assertRedirects(self.client.get(reverse(f'content:{name}', args=args)), reverse('accounts:accueil'))
        self.assertEqual(Content.objects.count(), 0)

    def test_contributor_without_course_right_refused(self):
        u = mk('c2@t.ml')
        ContributorProfile.objects.create(user=u, can_create_courses=False)
        self.client.force_login(u)
        self.assertEqual(self.client.get(reverse('content:create', args=['course'])).status_code, 302)

    def test_other_contributor_cannot_edit_or_act(self):
        c = self.content(0, status='draft')
        other = contributor('autre@t.ml')
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse('content:edit', args=[c.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('content:action', args=[c.pk]), {'action': 'publish'}).status_code, 404)

    def test_correction_only_by_td_author_or_staff(self):
        td = self.content(0, kind='td')
        other = contributor('autre@t.ml')
        url = reverse('content:create_correction', args=[td.pk])
        self.client.force_login(other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.author)
        r = self.client.post(url, {'title': 'Corrigé', 'subject': self.subject.pk, 'price_dc': 20, 'file': pdf()})
        c = Content.objects.get(kind='correction')
        self.assertRedirects(r, reverse('content:edit', args=[c.pk]))
        self.assertEqual((c.td, c.author, c.status), (td, self.author, 'draft'))

    def test_correction_must_belong_to_td_and_course_cannot(self):
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError), transaction.atomic():
            Content.objects.create(kind='correction', title='x', subject=self.subject, author=self.author)
        td = self.content(0, kind='td')
        with self.assertRaises(IntegrityError), transaction.atomic():
            Content.objects.create(kind='course', td=td, title='y', subject=self.subject, author=self.author)

    def test_publish_requires_material_and_archive_keeps_buyers(self):
        c = Content.objects.create(kind='course', title='Vide', subject=self.subject, author=self.author)
        self.client.force_login(self.author)
        self.client.post(reverse('content:action', args=[c.pk]), {'action': 'publish'})
        c.refresh_from_db()
        self.assertEqual(c.status, 'draft')
        c.body = 'du texte'
        c.price_dc = 20
        c.save()
        self.client.post(reverse('content:action', args=[c.pk]), {'action': 'publish'})
        c.refresh_from_db()
        self.assertEqual(c.status, 'pending')   # contributeur non « de confiance » : l'équipe valide
        from core import moderation
        moderation.approve(c)
        c.refresh_from_db()
        self.assertEqual(c.status, 'published')
        self.assertIsNotNone(c.published_at)
        wallet.credit(self.student, 20, DCTransaction.Kind.ADJUSTMENT)
        services.purchase(self.student, c)
        self.client.post(reverse('content:action', args=[c.pk]), {'action': 'archive'})
        c.refresh_from_db()
        self.assertEqual(c.status, 'archived')
        self.assertTrue(services.can_access(self.student, c))
        self.assertNotIn(c, list(Content.objects.filter(status='published')))

    def test_cannot_delete_published_or_sold_content(self):
        c = self.content(20)
        self.client.force_login(self.author)
        self.client.post(reverse('content:action', args=[c.pk]), {'action': 'delete'})
        self.assertTrue(Content.objects.filter(pk=c.pk).exists())
        c.status = 'draft'
        c.save()
        Purchase.objects.create(user=self.student, content=c, price_paid=20)
        self.client.post(reverse('content:action', args=[c.pk]), {'action': 'delete'})
        self.assertTrue(Content.objects.filter(pk=c.pk).exists())

    def test_draft_can_be_deleted(self):
        c = self.content(0, status='draft')
        self.client.force_login(self.author)
        r = self.client.post(reverse('content:action', args=[c.pk]), {'action': 'delete'})
        self.assertRedirects(r, reverse('content:mine'))
        self.assertFalse(Content.objects.filter(pk=c.pk).exists())

    def test_edit_without_new_file_keeps_old_file(self):
        c = self.content(0, status='draft')
        old = c.file.name
        self.client.force_login(self.author)
        self.client.post(reverse('content:edit', args=[c.pk]),
                         {'title': 'Renommé', 'subject': self.subject.pk, 'price_dc': 5})
        c.refresh_from_db()
        self.assertEqual((c.title, c.price_dc, c.file.name), ('Renommé', 5, old))

    def test_earnings_shown_on_mine(self):
        c = self.content(100)
        Purchase.objects.create(user=self.student, content=c, price_paid=100)
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(reverse('content:mine')).context['earned'], 75)
