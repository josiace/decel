from django.urls import path

from . import dashboard

app_name = 'analytics'

urlpatterns = [
    path('gestion/audience/', dashboard.audience, name='audience'),
    path('gestion/audience.csv', dashboard.export_csv, name='audience_csv'),
]
