"""Stockage PRIVÉ des fichiers de contenu : aucune adresse publique n'y mène.

Les fichiers ne sont servis que par une vue qui vérifie les droits d'accès (content.views.serve_file).
Pour passer à un stockage externe (bucket privé S3 / Supabase) en production, il suffit de changer
cette fonction : le reste du code ne dépend pas du disque.
"""
from django.conf import settings
from django.core.files.storage import FileSystemStorage


def get_private_storage():
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT, base_url=None)
