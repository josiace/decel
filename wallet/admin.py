from django.contrib import admin

from .models import DCTransaction, Wallet


class ReadOnlyAdmin(admin.ModelAdmin):
    """Le registre d'argent ne se modifie pas à la main : on passe par wallet.services
    (commande `adjust_wallet` en cas d'urgence), pour que chaque mouvement soit tracé."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Wallet)
class WalletAdmin(ReadOnlyAdmin):
    list_display = ['user', 'balance', 'updated_at']
    search_fields = ['user__email']


@admin.register(DCTransaction)
class DCTransactionAdmin(ReadOnlyAdmin):
    list_display = ['created_at', 'wallet', 'kind', 'amount', 'balance_after', 'description']
    list_filter = ['kind']
    search_fields = ['wallet__user__email', 'reference', 'description']
    date_hierarchy = 'created_at'
