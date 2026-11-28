from django.contrib import admin, messages
from django.urls import reverse
from django.utils.html import format_html
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from inbox.admin import send_message_action

from .models import ContributorProfile, User


class ContributorInline(admin.StackedInline):
    model = ContributorProfile
    fk_name = 'user'
    extra = 0
    can_delete = True


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ['-date_joined']
    list_display = ['email', 'first_name', 'last_name', 'country', 'is_staff', 'date_joined', 'data_link']
    readonly_fields = ['data_link']
    list_filter = ['is_staff', 'is_active', 'country']
    search_fields = ['email', 'first_name', 'last_name']
    inlines = [ContributorInline]
    actions = [send_message_action]
    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Profil', {'fields': ('first_name', 'last_name', 'phone_number', 'country', 'grade_level', 'theme')}),
        ('Droits', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Dates', {'fields': ('last_login', 'date_joined')}),
        ('Données', {'fields': ('data_link',)}),
    )
    @admin.display(description='Données')
    def data_link(self, obj):
        if not obj or not obj.pk:
            return '-'
        return format_html('<a class="button" href="{}">Voir les graphiques et données</a>', reverse('insights:staff_user', args=[obj.pk]))

    add_fieldsets = ((None, {'classes': ('wide',), 'fields': ('email', 'first_name', 'last_name', 'password1', 'password2')}),)


@admin.register(ContributorProfile)
class ContributorProfileAdmin(admin.ModelAdmin):
    """Liste des contributeurs : cocher « de confiance » pour qu'ils publient sans validation."""
    list_display = ['user', 'is_active', 'is_trusted']
    list_filter = ['is_trusted', 'is_active']
    list_editable = ['is_trusted']
    search_fields = ['user__email']
    raw_id_fields = ['user']
    actions = ['trust_selected', 'untrust_selected']

    @admin.action(description='Marquer de confiance (publication directe)')
    def trust_selected(self, request, queryset):
        n = queryset.update(is_trusted=True)
        messages.success(request, f'{n} contributeur(s) de confiance.')

    @admin.action(description='Retirer la confiance (validation requise)')
    def untrust_selected(self, request, queryset):
        n = queryset.update(is_trusted=False)
        messages.success(request, f'{n} contributeur(s) repassé(s) en validation.')
