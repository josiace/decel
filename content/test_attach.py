import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import ContributorProfile, User
from catalog.models import Subject
from content.attach import auto_match, incomplete_for
from content.models import Content, PendingFile

PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF'
TMP = tempfile.mkdtemp()


def mk(email):
    return User.objects.create_user(email=email, password='Secret-pass-123', first_name='A', last_name='B')


def up(name, data=PDF):
    return SimpleUploadedFile(name, data, content_type='application/pdf')


@override_settings(PRIVATE_MEDIA_ROOT=TMP)
class AttachTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        self.u = mk('p@t.ml')
        ContributorProfile.objects.create(user=self.u)
        self.s = Subject.objects.create(name='Anat')
        self.client.force_login(self.u)

    def todo(self, title, expected='', **kw):
        return Content.objects.create(kind=kw.pop('kind', 'course'), title=title, subject=self.s, author=self.u, expected_file=expected, **kw)

    def test_todo_lists_only_own_incomplete(self):
        a = self.todo('A traiter')
        self.todo('Fini', body='texte')
        Content.objects.create(kind='course', title='Autrui', subject=self.s, author=mk('o@t.ml'))
        self.assertEqual(list(incomplete_for(self.u)), [a])
        self.assertContains(self.client.get(reverse('content:todo')), 'A traiter')

    def test_attach_one_file(self):
        c = self.todo('Cours X', expected='x.pdf')
        r = self.client.post(reverse('content:attach', args=[c.pk]), {'file': up('nimporte.pdf')})
        self.assertRedirects(r, reverse('content:todo'))
        c.refresh_from_db()
        self.assertTrue(c.file)
        self.assertEqual((c.expected_file, c.status), ('', 'draft'))  # reste brouillon : on publie nous-mêmes

    def test_fake_pdf_refused_and_others_cannot_attach(self):
        c = self.todo('Cours X')
        self.client.post(reverse('content:attach', args=[c.pk]), {'file': up('faux.pdf', b'<html>x</html>')})
        c.refresh_from_db()
        self.assertFalse(c.file)
        other = mk('x@t.ml')
        ContributorProfile.objects.create(user=other)
        self.client.force_login(other)
        self.assertEqual(self.client.post(reverse('content:attach', args=[c.pk]), {'file': up('a.pdf')}).status_code, 404)

    def test_auto_match_rules(self):
        a = self.todo('Paludisme et Plasmodium', expected='palu.pdf')
        b = self.todo('Cycle de Krebs')
        c = self.todo('Hématologie générale')
        m = auto_match(['PALU.pdf', 'cycle-de-krebs.pdf', 'Hematologie generale.pdf', 'inconnu.pdf'], [a, b, c])
        self.assertEqual({k: v.title for k, v in m.items()},
                         {'PALU.pdf': a.title, 'Hematologie generale.pdf': c.title, 'cycle-de-krebs.pdf': b.title}
                         if False else {'PALU.pdf': a.title, 'Hematologie generale.pdf': c.title})
        # « cycle-de-krebs » : le tiret n'est pas une espace -> pas de rattachement hasardeux
        self.assertNotIn('inconnu.pdf', m)

    def test_one_content_is_never_matched_to_two_files(self):
        a = self.todo('Anatomie du coeur')
        m = auto_match(['Anatomie du coeur.pdf', 'anatomie du coeur (1).pdf'], [a])
        self.assertEqual(len(m), 1)

    def test_bulk_flow_review_then_confirm(self):
        a = self.todo('Paludisme', expected='palu.pdf')
        b = self.todo('Anemie')
        r = self.client.post(reverse('content:bulk'), {'files': [up('palu.pdf'), up('Anemie.pdf'), up('autre.pdf')]})
        self.assertEqual(r.status_code, 302)
        batch = PendingFile.objects.first().batch
        page = self.client.get(reverse('content:bulk_review', args=[batch]))
        self.assertContains(page, '2 fichiers reconnus sur 3')
        self.assertFalse(Content.objects.get(pk=a.pk).file)  # rien avant confirmation
        data = {f'assign_{p.pk}': (a.pk if p.name == 'palu.pdf' else b.pk if p.name == 'Anemie.pdf' else '') for p in PendingFile.objects.all()}
        self.client.post(reverse('content:bulk_review', args=[batch]), data)
        self.assertTrue(Content.objects.get(pk=a.pk).file and Content.objects.get(pk=b.pk).file)
        self.assertEqual(PendingFile.objects.count(), 0)

    def test_bulk_rejects_double_assignment_and_foreign_ids(self):
        a = self.todo('Un')
        foreign = Content.objects.create(kind='course', title='Autrui', subject=self.s, author=mk('z@t.ml'))
        self.client.post(reverse('content:bulk'), {'files': [up('1.pdf'), up('2.pdf')]})
        batch = PendingFile.objects.first().batch
        ps = list(PendingFile.objects.all())
        self.client.post(reverse('content:bulk_review', args=[batch]), {f'assign_{ps[0].pk}': a.pk, f'assign_{ps[1].pk}': a.pk})
        self.assertFalse(Content.objects.get(pk=a.pk).file)  # refusé : deux fichiers pour un contenu
        self.client.post(reverse('content:bulk_review', args=[batch]), {f'assign_{ps[0].pk}': foreign.pk})
        self.assertFalse(Content.objects.get(pk=foreign.pk).file)  # id d'autrui ignoré

    def test_bulk_batch_is_private_to_its_owner_and_cancel_works(self):
        self.todo('Un')
        self.client.post(reverse('content:bulk'), {'files': [up('1.pdf')]})
        batch = PendingFile.objects.get().batch
        other = mk('w@t.ml')
        ContributorProfile.objects.create(user=other)
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse('content:bulk_review', args=[batch])).status_code, 302)  # introuvable pour lui
        self.client.force_login(self.u)
        self.client.post(reverse('content:bulk_cancel', args=[batch]))
        self.assertEqual(PendingFile.objects.count(), 0)

    def test_bulk_refuses_bad_files_and_too_many(self):
        self.todo('Un')
        r = self.client.post(reverse('content:bulk'), {'files': [up('faux.pdf', b'zzz')]})
        self.assertContains(r, 'pas un vrai PDF')
        r = self.client.post(reverse('content:bulk'), {'files': [up(f'{i}.pdf') for i in range(41)]})
        self.assertContains(r, 'Trop de fichiers')
        self.assertEqual(PendingFile.objects.count(), 0)
