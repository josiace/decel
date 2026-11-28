from django.urls import path

from . import views

app_name = 'wallet'

urlpatterns = [
    path('portefeuille/', views.home, name='home'),
]
