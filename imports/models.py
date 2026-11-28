from django.conf import settings
from django.db import models

from core.storage import get_private_storage


class ImportJob(models.Model):
    """Fichiers envoyés en attente de confirmation. Supprimés après confirmation ou au bout de 24 h."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='import_jobs')
    csv_file = models.FileField(upload_to='imports/%Y/%m/', storage=get_private_storage, max_length=255)
    zip_file = models.FileField(upload_to='imports/%Y/%m/', storage=get_private_storage, blank=True, max_length=255)
    defaults = models.JSONField(default=dict)
    allow_duplicates = models.BooleanField(default=False)
    publish_after = models.BooleanField(default=False)
    multi = models.BooleanField(default=False)  # plusieurs CSV rangés dans un ZIP
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def delete_files(self):
        for f in (self.csv_file, self.zip_file):
            if f:
                f.delete(save=False)
