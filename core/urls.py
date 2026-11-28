from django.urls import path

from . import views

app_name = 'core'

urlpatterns = [
    path('', views.home, name='home'),
    path('sw.js', views.service_worker, name='service_worker'),
    path('manifest.webmanifest', views.manifest, name='manifest'),
    path('robots.txt', views.robots_txt, name='robots'),
    path('comment-ca-marche/', views.how_it_works, name='how_it_works'),
    path('confidentialite/', views.privacy, name='privacy'),
    path('sante', views.health, name='health'),
    path('img/accueil/<slug:slot>/', views.home_image, name='home_image'),
    path('hors-ligne/', views.offline, name='offline'),
]
