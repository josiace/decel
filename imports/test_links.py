from django.db import IntegrityError, transaction
from django.urls import reverse

from content.forms import ContentForm
from content.models import Content
from exams.forms import ExamForm
from exams.models import Exam

from . import engine
from .tests import ImportBase, mk

H = 'type,matiere,niveau,examen,titre,question,a,b,correct,td,cours\n'


class LinkedCourseTests(ImportBase):
    def course(self, title='Cours A', status='published', author=None):
        return Content.objects.create(kind='course', title=title, subject=self.subject, author=author or self.user,
                                      body='x', status=status)

    def test_td_links_to_existing_course(self):
        c = self.course()
        engine.apply_plan(self.user, self.plan(H + f'td,Parasitologie,,,TD1,,,,,,{c.title}\n'))
        self.assertEqual(Content.objects.get(kind='td').course, c)

    def test_td_and_exam_link_to_course_in_same_file(self):
        csv = (H + 'cours,Parasitologie,,,Cours B,,,,,,\n' + 'td,Parasitologie,,,TD2,,,,,,cours b\n'
               + 'question,Parasitologie,,Ex1,,Q?,v,f,A,,Cours B\n')
        engine.apply_plan(self.user, self.plan(csv))
        b = Content.objects.get(title='Cours B')
        self.assertEqual(Content.objects.get(kind='td').course, b)
        self.assertEqual(Exam.objects.get().course, b)

    def test_unknown_course_creates_placeholder_draft(self):
        plan = self.plan(H + 'td,Parasitologie,Licence 2,,TD3,,,,,,Cours futur\n')
        engine.apply_plan(self.user, plan)
        ph = Content.objects.get(kind='course')
        self.assertEqual((ph.title, ph.status, ph.has_material, ph.grade_level.name), ('Cours futur', 'draft', False, 'Licence 2'))
        self.assertEqual(Content.objects.get(kind='td').course, ph)

    def test_other_authors_course_is_not_linked(self):
        other = mk('other@t.ml')
        self.course('Secret', author=other)
        engine.apply_plan(self.user, self.plan(H + 'td,Parasitologie,,,TD4,,,,,,Secret\n'))
        self.assertNotEqual(Content.objects.get(kind='td').course.author, other)  # nouvelle fiche à soi, pas celle d'autrui

    def test_ambiguous_course_refused(self):
        self.course('Doublon')
        self.course('doublon')
        errs = self.errors(H + 'td,Parasitologie,,,TD5,,,,,,Doublon\n')
        self.assertTrue(any('ambigu' in e for e in errs))

    def test_exam_with_two_different_courses_refused(self):
        errs = self.errors(H + 'question,Parasitologie,,Ex2,,Q1?,v,f,A,,C1\n' + 'question,,,Ex2,,Q2?,v,f,A,,C2\n')
        self.assertTrue(any('deux cours' in e for e in errs))

    def test_after_import_course_is_completed_and_link_works_for_students(self):
        engine.apply_plan(self.user, self.plan(H + 'td,Parasitologie,,,TD6,,,,,,Cours PDF\n'))
        course, td = Content.objects.get(kind='course'), Content.objects.get(kind='td')
        td.status = 'published'
        td.save()
        student = mk('stu@t.ml')
        self.client.force_login(student)
        self.assertNotContains(self.client.get(td.get_absolute_url()), 'Lire le cours associé')  # brouillon : caché
        course.body = 'Le cours'
        course.status = 'published'
        course.save()
        r = self.client.get(td.get_absolute_url())
        self.assertContains(r, 'Lire le cours associé')
        self.assertContains(r, course.get_absolute_url())
        self.assertContains(self.client.get(course.get_absolute_url()), "S'entraîner sur ce cours")

    def test_correction_inherits_course_of_its_td(self):
        c = self.course()
        td = Content.objects.create(kind='td', title='T', subject=self.subject, author=self.user, course=c, status='published')
        co = Content.objects.create(kind='correction', title='C', subject=self.subject, author=self.user, td=td, status='published')
        self.assertEqual(co.linked_course, c)

    def test_course_cannot_have_a_course(self):
        c = self.course()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Content.objects.create(kind='course', title='X', subject=self.subject, author=self.user, course=c)

    def test_forms_only_offer_own_courses(self):
        mine, theirs = self.course('Mien'), self.course('Leur', author=mk('o2@t.ml'))
        form = ContentForm(kind='td', author=self.user)
        self.assertEqual(list(form.fields['course'].queryset), [mine])
        self.assertNotIn('course', ContentForm(kind='course', author=self.user).fields)
        self.assertEqual(list(ExamForm(author=self.user).fields['course'].queryset), [mine])
        bad = ContentForm({'title': 'T', 'subject': self.subject.pk, 'course': theirs.pk, 'price_dc': 0}, kind='td', author=self.user)
        self.assertFalse(bad.is_valid())

    def test_exam_pages_show_course_link(self):
        c = self.course()
        e = Exam.objects.create(title='E', subject=self.subject, author=self.user, course=c, status='published')
        self.client.force_login(mk('s2@t.ml'))
        self.assertContains(self.client.get(e.get_absolute_url()), 'Réviser avec le cours')


class CsvChapterTests(ImportBase):
    def test_chapitre_column_groups_two_lessons_and_a_td(self):
        h = 'type,matiere,titre,chapitre,texte\n'
        csv = (h + 'cours,Parasitologie,Paludisme Pr A,Chapitre 2 - Paludisme,x\n'
               + 'cours,Parasitologie,Paludisme Pr B,paludisme,x\n'
               + 'td,Parasitologie,TD paludisme,Chapitre 2,x\n')
        engine.apply_plan(self.user, self.plan(csv))
        ids = set(Content.objects.values_list('chapter_id', flat=True))
        self.assertEqual(len(ids), 1)
        from exams.models import Chapter
        self.assertEqual(Chapter.objects.get().number, 2)
