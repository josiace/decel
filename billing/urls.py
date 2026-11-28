from django.urls import path

from . import views

app_name = 'billing'

urlpatterns = [
    path('recharger/', views.home, name='home'),
    path('recharger/<str:kind>/<int:pk>/', views.new_request, name='new'),
    path('mes-paiements/', views.my_requests, name='requests'),
]
