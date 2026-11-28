from django.urls import path

from . import attach, browse, manage, papers, quick, views

app_name = 'content'

urlpatterns = [
    path('apprendre/', views.content_list, name='list'),
    path('apprendre/filiere/<slug:slug>/', browse.track, name='track'),
    path('apprendre/niveau/<int:pk>-<slug:slug>/', browse.grade, name='grade'),
    path('apprendre/niveau/<int:pk>-<slug:slug>/<slug:subject_slug>/', browse.hub, name='hub'),
    path('apprendre/chapitre/<int:pk>-<slug:slug>/', browse.chapter, name='chapter'),
    path('apprendre/<int:pk>-<slug:slug>/', views.detail, name='detail'),
    path('apprendre/<int:pk>/lire/', views.read, name='read'),
    path('apprendre/<int:pk>/acheter/', views.purchase, name='purchase'),
    path('apprendre/<int:pk>/terminer/', views.complete, name='complete'),
    path('apprendre/<int:pk>/noter/', views.review, name='review'),
    path('anciens-sujets/', papers.landing, name='papers'),
    path('anciens-sujets/niveau/<int:pk>-<slug:slug>/', papers.grade, name='papers_grade'),
    path('fichiers/contenu/<int:pk>/', views.serve_file, name='file'),
    path('contributeur/', manage.mine, name='mine'),
    path('contributeur/a-completer/', attach.todo, name='todo'),
    path('contributeur/<int:pk>/fichier/', attach.attach_one, name='attach'),
    path('contributeur/pdf-en-lot/', attach.bulk, name='bulk'),
    path('contributeur/pdf-en-lot/<str:batch>/', attach.bulk_review, name='bulk_review'),
    path('contributeur/pdf-en-lot/<str:batch>/annuler/', attach.bulk_cancel, name='bulk_cancel'),
    path('contributeur/ajouter/', manage.add, name='add'),
    path('contributeur/chapitres/', manage.chapters_json, name='chapters_json'),
    path('contributeur/depot-rapide/', quick.start, name='quick'),
    path('contributeur/depot-rapide/<str:batch>/', quick.review, name='quick_review'),
    path('contributeur/depot-rapide/<str:batch>/annuler/', quick.cancel, name='quick_cancel'),
    path('contributeur/nouveau/<slug:kind>/', manage.create, name='create'),
    path('contributeur/corrige/<int:td_pk>/', manage.create_correction, name='create_correction'),
    path('contributeur/<int:pk>/modifier/', manage.edit, name='edit'),
    path('contributeur/<int:pk>/action/', manage.action, name='action'),
    path('contributeur/tout-publier/', manage.publish_all, name='publish_all'),
]
