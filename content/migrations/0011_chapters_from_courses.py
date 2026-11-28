"""Donne un chapitre à l'existant : chaque cours devient (ou rejoint) un chapitre de sa matière et de sa classe ;
les résumés, TD, vidéos et examens liés à un cours prennent le chapitre de ce cours."""
from django.db import migrations


def forwards(apps, schema_editor):
    Content = apps.get_model('content', 'Content')
    Exam = apps.get_model('exams', 'Exam')
    Chapter = apps.get_model('exams', 'Chapter')
    for course in Content.objects.filter(kind='course', chapter__isnull=True).order_by('id'):
        name = ' '.join(course.title.split())[:100] or 'Chapitre'
        chapter = Chapter.objects.filter(subject_id=course.subject_id, grade_level_id=course.grade_level_id, name__iexact=name).first()
        if chapter is None:
            chapter = Chapter.objects.create(subject_id=course.subject_id, grade_level_id=course.grade_level_id, name=name,
                                             created_by_id=course.author_id)
        Content.objects.filter(pk=course.pk).update(chapter_id=chapter.pk)
    for item in Content.objects.filter(course__isnull=False, chapter__isnull=True).select_related('course'):
        if item.course.chapter_id:
            Content.objects.filter(pk=item.pk).update(chapter_id=item.course.chapter_id)
    for exam in Exam.objects.filter(course__isnull=False, chapter__isnull=True).select_related('course'):
        if exam.course.chapter_id:
            Exam.objects.filter(pk=exam.pk).update(chapter_id=exam.course.chapter_id)


class Migration(migrations.Migration):
    dependencies = [('content', '0010_content_chapter'), ('exams', '0008_chapters_grade_number')]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
