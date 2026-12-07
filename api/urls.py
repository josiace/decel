from django.urls import path

from . import offline, views

app_name = 'api'

urlpatterns = [
    path('auth/connexion/', views.auth_connexion, name='auth_connexion'),
    path('auth/deconnexion/', views.auth_deconnexion, name='auth_deconnexion'),
    path('auth/me/', views.auth_me, name='auth_me'),
    path('catalogue/', views.catalogue, name='catalogue'),
    path('contenus/', views.contenus_list, name='contenus'),
    path('contenus/<int:pk>/', views.contenu_detail, name='contenu'),
    path('examens/', views.examens_list, name='examens'),
    path('examens/<int:pk>/', views.examen_detail, name='examen'),
    path('examens/<int:pk>/demarrer/', views.examen_demarrer, name='examen_demarrer'),
    path('examens/<int:pk>/reponses/', views.examen_reponses, name='examen_reponses'),
    path('examens/<int:pk>/remettre/', views.examen_remettre, name='examen_remettre'),
    path('progres/', views.progres, name='progres'),
    path('classement/', views.classement, name='classement'),
    path('portefeuille/', views.portefeuille, name='portefeuille'),
    path('hors-ligne/etat/', offline.hors_ligne_etat, name='hors_ligne_etat'),
    path('hors-ligne/paquet/', offline.hors_ligne_paquet, name='hors_ligne_paquet'),
    path('hors-ligne/synchroniser/', offline.hors_ligne_synchroniser, name='hors_ligne_synchroniser'),
]
