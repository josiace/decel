from django.contrib import admin, messages

from core import moderation

from . import services
from .models import Completion, Content, Purchase, Review


def report_moderation(request, res, label):
    if res['ok']:
        messages.success(request, f"{res['ok']} {label}.")
    for title, reason in res['skipped'][:10]:
        messages.warning(request, f'« {title} » non traité : {reason}')
    if not res['ok'] and not res['skipped']:
        messages.info(request, "Rien à faire : seuls les éléments « En attente de validation » sont concernés.")


@admin.register(Content)
class ContentAdmin(admin.ModelAdmin):
    list_display = ['title', 'kind', 'subject', 'author', 'price_dc', 'status', 'published_at']
    list_filter = ['kind', 'status', 'subject', 'country', 'grade_level']
    search_fields = ['title', 'author__email']
    raw_id_fields = ['author', 'td']
    actions = ['approve_selected', 'reject_selected', 'archive_selected']

    @admin.action(description='Valider et publier la sélection (en attente)')
    def approve_selected(self, request, queryset):
        report_moderation(request, moderation.process_many(queryset.filter(status=Content.Status.PENDING), moderation.approve), 'publié(s)')

    @admin.action(description='Renvoyer en brouillon (à revoir)')
    def reject_selected(self, request, queryset):
        report_moderation(request, moderation.process_many(queryset.filter(status=Content.Status.PENDING), moderation.reject), 'renvoyé(s) en brouillon')

    @admin.action(description='Retirer du catalogue (archiver)')
    def archive_selected(self, request, queryset):
        for content in queryset:
            services.archive(content)


@admin.register(Purchase)
class PurchaseAdmin(admin.ModelAdmin):
    """Lecture seule : un achat est une écriture d'argent."""
    list_display = ['created_at', 'user', 'content', 'price_paid']
    search_fields = ['user__email', 'content__title']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(Review)
admin.site.register(Completion)
