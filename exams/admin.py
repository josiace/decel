from django.contrib import admin, messages
from django.db import transaction

from content.admin import report_moderation
from core import moderation

from . import services
from .models import Attempt, Chapter, Choice, Exam, ExamSettings, Question


class ChoiceInline(admin.TabularInline):
    model = Choice
    extra = 0


@admin.register(ExamSettings)
class ExamSettingsAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return not ExamSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Exam)
class ExamAdmin(admin.ModelAdmin):
    list_display = ['title', 'subject', 'author', 'status', 'published_at']
    list_filter = ['status', 'subject']
    search_fields = ['title', 'author__email']
    raw_id_fields = ['author']
    actions = ['approve_selected', 'reject_selected', 'archive_selected', 'regrade_selected']

    @admin.action(description='Valider et publier la sélection (en attente)')
    def approve_selected(self, request, queryset):
        report_moderation(request, moderation.process_many(queryset.filter(status=Exam.Status.PENDING), moderation.approve), 'publié(s)')

    @admin.action(description='Renvoyer en brouillon (à revoir)')
    def reject_selected(self, request, queryset):
        report_moderation(request, moderation.process_many(queryset.filter(status=Exam.Status.PENDING), moderation.reject), 'renvoyé(s) en brouillon')

    @admin.action(description='Retirer du catalogue (archiver)')
    def archive_selected(self, request, queryset):
        for exam in queryset:
            services.archive(exam)

    @admin.action(description='Recalculer les notes déjà remises')
    def regrade_selected(self, request, queryset):
        for exam in queryset:
            services.regrade_exam(exam)


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'exam', 'points', 'grading_mode']
    list_filter = ['grading_mode']
    inlines = [ChoiceInline]
    raw_id_fields = ['exam']


@admin.register(Attempt)
class AttemptAdmin(admin.ModelAdmin):
    """Lecture seule : une tentative est un résultat."""
    list_display = ['user', 'exam', 'status', 'score_half', 'max_half', 'submitted_at']
    list_filter = ['status']
    search_fields = ['user__email', 'exam__title']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


def merge_chapters(chapters):
    """Fusionne des chapitres : tout (contenus, examens, questions) passe au premier (le plus ancien)."""
    chapters = sorted(chapters, key=lambda c: c.pk)
    target, others = chapters[0], chapters[1:]
    with transaction.atomic():
        for other in others:
            for rel in Chapter._meta.related_objects:
                if rel.one_to_many:
                    rel.related_model.objects.filter(**{rel.field.name: other}).update(**{rel.field.name: target})
            if not target.number and other.number:
                target.number = other.number
                target.save(update_fields=['number'])
            other.delete()
    return target


@admin.register(Chapter)
class ChapterAdmin(admin.ModelAdmin):
    list_display = ['name', 'number', 'subject', 'grade_level', 'created_by', 'created_at']
    list_filter = ['subject', 'grade_level']
    search_fields = ['name', 'subject__name']
    raw_id_fields = ['created_by']
    actions = ['merge_selected']

    @admin.action(description='Fusionner les chapitres sélectionnés (doublons)')
    def merge_selected(self, request, queryset):
        chapters = list(queryset)
        if len({(c.subject_id, c.grade_level_id) for c in chapters}) != 1 or len(chapters) < 2:
            self.message_user(request, 'Choisis au moins 2 chapitres de la même matière et de la même classe.', messages.ERROR)
            return
        target = merge_chapters(chapters)
        self.message_user(request, f'{len(chapters)} chapitres fusionnés dans « {target.label} ».')
