from django.urls import path

from . import views

app_name = 'inbox'

urlpatterns = [
    path('messages/', views.inbox, name='inbox'),
    path('messages/nouveau/', views.new, name='new'),
    path('messages/<int:pk>/', views.thread, name='thread'),
    path('notifications/', views.notifications, name='notifications'),
    path('annonces/<int:pk>/fermer/', views.dismiss, name='dismiss'),
]
