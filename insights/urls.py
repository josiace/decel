from django.urls import path

from . import views

app_name = 'insights'

urlpatterns = [
    path('analyses/', views.me, name='me'),
    path('analyses/contributeur/', views.contributor, name='contributor'),
    path('gestion/utilisateurs/<int:pk>/', views.staff_user, name='staff_user'),
]
