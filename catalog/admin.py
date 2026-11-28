from django.contrib import admin

from .models import Country, GradeLevel, Subject, Track


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ['name', 'icon', 'is_active', 'created_by', 'created_at']
    list_filter = ['is_active']
    search_fields = ['name']


@admin.register(Country)
class CountryAdmin(admin.ModelAdmin):
    list_display = ['name', 'code', 'is_active']
    search_fields = ['name', 'code']


@admin.register(Track)
class TrackAdmin(admin.ModelAdmin):
    list_display = ['name', 'order', 'is_active']
    search_fields = ['name']


@admin.register(GradeLevel)
class GradeLevelAdmin(admin.ModelAdmin):
    list_display = ['name', 'track', 'order', 'is_active']
    list_filter = ['track', 'is_active']
    search_fields = ['name']
