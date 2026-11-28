from django.contrib import admin

from .models import Pageview, SearchQuery


class ReadOnly(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(SearchQuery)
class SearchQueryAdmin(ReadOnly):
    list_display = ['q', 'scope', 'results', 'created_at']
    list_filter = ['scope']
    search_fields = ['q']


@admin.register(Pageview)
class PageviewAdmin(ReadOnly):
    list_display = ['path', 'route', 'device', 'referrer_host', 'utm_source', 'created_at']
    list_filter = ['device', 'route']
    search_fields = ['path', 'referrer_host']
