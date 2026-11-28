from django.contrib.auth.views import LogoutView
from django.urls import path
from django.views.decorators.http import require_POST

from . import views

app_name = 'accounts'

urlpatterns = [
    path('connexion/', views.EmailLoginView.as_view(), name='login'),
    path('inscription/', views.register, name='register'),
    path('deconnexion/', require_POST(LogoutView.as_view()), name='logout'),
    path('accueil/', views.accueil, name='accueil'),
    path('profil/', views.profile, name='profile'),
    path('creer/', views.creer, name='creer'),
    path('apparence/', views.appearance, name='appearance'),
]
