"""Contrôle des fichiers envoyés : extension, taille ET contenu réel (pas seulement le nom)."""
import io
import os

from django import forms
from django.conf import settings

from .models import IMAGE_EXT, OFFICE_EXT, PDF_EXT

ALLOWED_EXT = PDF_EXT + IMAGE_EXT + OFFICE_EXT


def validate_upload(upload):
    ext = os.path.splitext(upload.name)[1].lower()
    if ext not in ALLOWED_EXT:
        raise forms.ValidationError('Format non accepté. Envoie un PDF, une photo (JPG, PNG, WebP) ou un document Word / PowerPoint.')
    limit = settings.MAX_UPLOAD_MB * 1024 * 1024
    if upload.size > limit:
        raise forms.ValidationError(f'Fichier trop lourd (maximum {settings.MAX_UPLOAD_MB} Mo).')
    upload.seek(0)
    head = upload.read(8)
    upload.seek(0)
    if ext in PDF_EXT and not head.startswith(b'%PDF-'):
        raise forms.ValidationError("Ce fichier n'est pas un vrai PDF.")
    if ext in ('.docx', '.pptx') and not head.startswith(b'PK'):
        raise forms.ValidationError("Ce fichier n'est pas un vrai document Office.")
    if ext in ('.doc', '.ppt') and not head.startswith(b'\xd0\xcf\x11\xe0'):
        raise forms.ValidationError("Ce fichier n'est pas un vrai document Office.")
    if ext in IMAGE_EXT:
        try:
            from PIL import Image
            Image.open(io.BytesIO(upload.read())).verify()
        except Exception:
            raise forms.ValidationError("Cette image est illisible ou abîmée.")
        finally:
            upload.seek(0)
    return upload
