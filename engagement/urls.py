from django.urls import path

from . import views

app_name = 'engagement'

urlpatterns = [
    path('progres/', views.progress, name='progress'),
    path('classement/', views.leaderboard, name='leaderboard'),
    path('classement/visibilite/', views.toggle_visibility, name='visibility'),
    path('inviter/', views.invite, name='invite'),
    path('invitation/<str:code>/', views.invitation, name='invitation'),
    path('partage/<str:token>/', views.shared_result, name='shared'),
    path('partage/<str:token>/image.png', views.shared_result_image, name='shared_image'),
]
