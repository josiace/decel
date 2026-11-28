"""Optimisation des photos envoyées (connexions lentes, stockage léger)."""
import io
import os

from django.core.files.base import ContentFile

IMAGE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.webp')
MAX_SIDE = 1600
JPEG_QUALITY = 82


def is_image_name(name):
    return (name or '').lower().endswith(IMAGE_EXTENSIONS)


def optimize_image(uploaded, max_side=MAX_SIDE, quality=JPEG_QUALITY):
    """
    Réduit une photo (côté max 1600 px) et la recompresse en JPEG (ou PNG si transparence).
    Retourne un ContentFile prêt à être assigné à un ImageField/FileField.
    En cas de problème, renvoie le fichier d'origine sans le modifier.
    """
    try:
        from PIL import Image, ImageOps
        uploaded.seek(0)
        img = Image.open(uploaded)
        img = ImageOps.exif_transpose(img)  # photos de téléphone : bonne orientation
        has_alpha = img.mode in ('RGBA', 'LA') or (img.mode == 'P' and 'transparency' in img.info)
        img.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        base = os.path.splitext(os.path.basename(uploaded.name))[0]
        if has_alpha:
            img.save(buf, format='PNG', optimize=True)
            name = f'{base}.png'
        else:
            img.convert('RGB').save(buf, format='JPEG', quality=quality, optimize=True, progressive=True)
            name = f'{base}.jpg'
        return ContentFile(buf.getvalue(), name=name)
    except Exception:
        uploaded.seek(0)
        return uploaded
