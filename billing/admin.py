from django.contrib import admin, messages

from . import services
from .models import DCPack, PaymentRequest, PaymentSettings, Plan, SubscriptionPeriod


@admin.register(DCPack)
class DCPackAdmin(admin.ModelAdmin):
    list_display = ['name', 'price_fcfa', 'dc', 'is_active', 'position']
    list_editable = ['price_fcfa', 'dc', 'is_active', 'position']


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ['name', 'price_fcfa', 'days', 'is_active', 'position']
    list_editable = ['price_fcfa', 'is_active', 'position']


@admin.register(PaymentSettings)
class PaymentSettingsAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return not PaymentSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PaymentRequest)
class PaymentRequestAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'user', 'label', 'amount_fcfa', 'method', 'reference', 'status']
    list_filter = ['status', 'kind', 'method']
    search_fields = ['reference', 'user__email']
    date_hierarchy = 'created_at'
    actions = ['approve_selected', 'reject_selected']

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields]  # une demande ne se modifie pas : on la valide ou on la refuse

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description='Valider (crédite les DC / active l\'abonnement)')
    def approve_selected(self, request, queryset):
        done = 0
        for p in queryset.filter(status='pending'):
            try:
                services.approve(p, request.user)
                done += 1
            except services.BillingError as exc:
                self.message_user(request, f'{p.pk} : {exc}', messages.ERROR)
        self.message_user(request, f'{done} demande(s) validée(s).')

    @admin.action(description='Refuser (« Paiement introuvable »)')
    def reject_selected(self, request, queryset):
        done = 0
        for p in queryset.filter(status='pending'):
            services.reject(p, request.user, 'Paiement introuvable : vérifie la référence et le montant, puis refais la demande.')
            done += 1
        self.message_user(request, f'{done} demande(s) refusée(s).')


@admin.register(SubscriptionPeriod)
class SubscriptionPeriodAdmin(admin.ModelAdmin):
    list_display = ['user', 'plan_name', 'starts_at', 'ends_at']
    search_fields = ['user__email']
    raw_id_fields = ['user', 'payment']
