from django.urls import path

from . import manage, views

app_name = 'exams'

urlpatterns = [
    path('examens/', views.exam_list, name='list'),
    path('examens/<int:pk>-<slug:slug>/', views.detail, name='detail'),
    path('examens/<int:pk>/commencer/', views.start, name='start'),
    path('examens/tentative/<int:pk>/', views.take, name='take'),
    path('examens/tentative/<int:pk>/sauvegarder/', views.autosave, name='autosave'),
    path('examens/tentative/<int:pk>/remettre/', views.submit, name='submit'),
    path('examens/tentative/<int:pk>/resultat/', views.result, name='result'),
    path('examens/mes-erreurs/', views.my_errors, name='errors'),
    path('fichiers/question/<int:pk>/', views.question_image, name='image'),
    path('contributeur/examens/', manage.mine, name='mine'),
    path('contributeur/examens/nouveau/', manage.create, name='create'),
    path('contributeur/examens/<int:pk>/', manage.edit, name='edit'),
    path('contributeur/examens/modele.csv', manage.csv_template, name='csv_template'),
    path('contributeur/examens/<int:pk>/importer/', manage.import_csv, name='import_csv'),
    path('contributeur/examens/<int:pk>/action/', manage.action, name='action'),
    path('contributeur/examens/tout-publier/', manage.publish_all, name='publish_all'),
    path('contributeur/examens/<int:pk>/question/', manage.question_edit, name='question_new'),
    path('contributeur/examens/<int:pk>/question/<int:qpk>/', manage.question_edit, name='question_edit'),
    path('contributeur/examens/<int:pk>/question/<int:qpk>/supprimer/', manage.question_delete, name='question_delete'),
]
