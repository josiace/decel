from django.urls import path

from . import views

app_name = 'promo'

urlpatterns = [path('code-promo/', views.redeem, name='redeem')]
