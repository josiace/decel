from django.contrib import admin

from .models import PromoCode, Redemption


@admin.register(PromoCode)
class PromoCodeAdmin(admin.ModelAdmin):
    list_display = ['code', 'kind', 'value', 'used', 'max_uses', 'expires_at', 'is_active', 'note']
    list_filter = ['kind', 'is_active']
    search_fields = ['code', 'note']

    @admin.display(description='Utilisés')
    def used(self, obj):
        return obj.redemptions.count()

    def get_readonly_fields(self, request, obj=None):
        return ['kind', 'value'] if obj else []  # une fois créé, l'offre ne change plus (désactive et crée un autre code)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Redemption)
class RedemptionAdmin(admin.ModelAdmin):
    list_display = ['code', 'user', 'kind', 'value', 'created_at']
    list_filter = ['kind']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
