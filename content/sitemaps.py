from django.contrib.sitemaps import Sitemap
from django.db.models import Count
from django.urls import reverse

from catalog.models import GradeLevel, Subject, Track
from exams.models import Chapter, Exam

from .models import Content


class ContentSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.7

    def items(self):
        return (Content.objects.filter(status=Content.Status.PUBLISHED).exclude(kind=Content.Kind.CORRECTION)
                .select_related('subject', 'grade_level', 'grade_level__track'))

    def lastmod(self, obj):
        return obj.updated_at


class ExamSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.7

    def items(self):
        return Exam.objects.filter(status=Exam.Status.PUBLISHED).select_related('subject')

    def lastmod(self, obj):
        return obj.updated_at


class ChapterSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        ids = set(Content.objects.filter(status=Content.Status.PUBLISHED, chapter__isnull=False).values_list('chapter_id', flat=True))
        ids |= set(Exam.objects.filter(status=Exam.Status.PUBLISHED, chapter__isnull=False).values_list('chapter_id', flat=True))
        return Chapter.objects.filter(pk__in=ids).select_related('subject', 'grade_level')


class BrowseSitemap(Sitemap):
    """Facultés, classes et matières : les pages « portes d'entrée » du référencement."""
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        grades = list(GradeLevel.objects.filter(is_active=True).select_related('track'))
        published = Content.objects.filter(status=Content.Status.PUBLISHED, grade_level__in=grades).exclude(kind=Content.Kind.CORRECTION)
        pairs = {(r['grade_level_id'], r['subject_id']) for r in published.values('grade_level_id', 'subject_id').annotate(n=Count('id'))}
        pairs |= {(r['grade_level_id'], r['subject_id']) for r in Exam.objects.filter(status=Exam.Status.PUBLISHED, grade_level__in=grades)
                  .values('grade_level_id', 'subject_id').annotate(n=Count('id'))}
        by_grade = {g.pk: g for g in grades}
        subjects = {s.pk: s for s in Subject.objects.filter(is_active=True)}
        pairs = [(g, s) for g, s in sorted(pairs) if g in by_grade and s in subjects]
        live_grades = {g for g, _ in pairs}  # pas de page « vide » dans le sitemap : elle serait jugée sans valeur
        out = [by_grade[g] for g in sorted(live_grades)]
        live_tracks = {by_grade[g].track_id for g in live_grades if by_grade[g].track_id}
        out = list(Track.objects.filter(pk__in=live_tracks, is_active=True)) + out
        out += [('hub', by_grade[g], subjects[s]) for g, s in pairs]
        return out

    def location(self, item):
        if isinstance(item, tuple):
            _, g, s = item
            return reverse('content:hub', args=[g.pk, g.slug, s.slug])
        return item.get_absolute_url()


class StaticSitemap(Sitemap):
    changefreq = 'daily'
    priority = 0.9

    def items(self):
        return ['core:home', 'content:list', 'content:papers', 'exams:list', 'core:how_it_works', 'core:privacy']

    def location(self, item):
        return reverse(item)
