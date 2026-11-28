from django.urls import path

from . import views

app_name = 'imports'

urlpatterns = [
    path('contributeur/import/', views.upload, name='upload'),
    path('contributeur/import/modele.csv', views.template, name='template'),
    path('contributeur/import/<int:pk>/confirmer/', views.confirm, name='confirm'),
    path('contributeur/import/<int:pk>/annuler/', views.cancel, name='cancel'),
]
