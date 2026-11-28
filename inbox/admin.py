from django import forms
from django.contrib import admin, messages
from django.template.response import TemplateResponse
from django.utils.html import format_html, format_html_join

from . import services
from .models import Announcement, Message, Notification, Thread


class ReplyForm(forms.ModelForm):
    reply = forms.CharField(label='Ta réponse', required=False, max_length=2000, widget=forms.Textarea(attrs={'rows': 5, 'style': 'width:100%'}),
                            help_text="L'utilisateur la reçoit en notification. Laisse vide pour seulement modifier la conversation.")

    class Meta:
        model = Thread
        fields = ['subject', 'is_closed']


@admin.register(Thread)
class ThreadAdmin(admin.ModelAdmin):
    form = ReplyForm
    list_display = ['subject', 'user', 'a_traiter', 'last_message_at', 'is_closed']
    list_filter = ['staff_unread', 'is_closed']
    search_fields = ['subject', 'user__email', 'user__first_name', 'user__last_name']
    readonly_fields = ['user', 'history']
    fields = ['user', 'subject', 'history', 'reply', 'is_closed']
    ordering = ['-staff_unread', '-last_message_at']

    @admin.display(description='À répondre', boolean=True, ordering='staff_unread')
    def a_traiter(self, obj):
        return obj.staff_unread

    @admin.display(description='Échanges')
    def history(self, obj):
        if not obj or not obj.pk:
            return '-'
        rows = [(('Équipe' if m.from_staff else str(obj.user)), m.created_at.strftime('%d/%m %H:%M'), m.body) for m in obj.messages.all()]
        return format_html_join('', '<p style="margin:0 0 10px"><b>{}</b> <small>{}</small><br>{}</p>', rows)

    def has_add_permission(self, request):
        return False  # on écrit depuis la liste des utilisateurs (action « Envoyer un message »)

    def change_view(self, request, object_id, form_url='', extra_context=None):
        if request.method == 'GET':
            t = Thread.objects.filter(pk=object_id).first()
            if t:
                services.mark_read(t, as_staff=True)
        return super().change_view(request, object_id, form_url, extra_context)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        reply = (form.cleaned_data.get('reply') or '').strip()
        if reply:
            services.add_message(obj, request.user, reply, from_staff=True)
            services.mark_read(obj, as_staff=True)
            messages.success(request, 'Réponse envoyée.')


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ['text', 'level', 'audience', 'starts_at', 'ends_at', 'is_active', 'hide_if_installed']
    list_editable = ['is_active']
    list_filter = ['is_active', 'audience', 'level']


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ['text', 'user', 'created_at', 'read_at']
    search_fields = ['user__email', 'text']
    list_filter = ['read_at']

    def has_add_permission(self, request):
        return False


def send_message_action(modeladmin, request, queryset):
    """Action de la liste des utilisateurs : écrire à ceux qu'on a cochés (une conversation privée chacun)."""
    users = list(queryset)
    if 'apply' in request.POST:
        try:
            n = services.broadcast(users, request.POST.get('subject', ''), request.POST.get('body', ''), request.user)
            modeladmin.message_user(request, f'Message envoyé à {n} utilisateur{"s" if n > 1 else ""}.', messages.SUCCESS)
            return None
        except services.InboxError as e:
            modeladmin.message_user(request, str(e), messages.ERROR)
    ctx = {**modeladmin.admin_site.each_context(request), 'title': 'Envoyer un message', 'users': users[:50], 'count': len(users),
           'too_many': len(users) > services.MAX_BROADCAST, 'ids': [u.pk for u in users], 'action': 'send_message_action',
           'opts': modeladmin.model._meta, 'subject': request.POST.get('subject', ''), 'body': request.POST.get('body', '')}
    return TemplateResponse(request, 'admin/inbox/send_message.html', ctx)


send_message_action.short_description = 'Envoyer un message aux utilisateurs sélectionnés'
