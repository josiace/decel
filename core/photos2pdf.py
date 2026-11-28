"""Assemble plusieurs photos (TD photographié page par page) en un seul PDF léger."""
import io
import os

from django.core.files.base import ContentFile

MAX_PHOTOS = 30
PAGE_SIDE = 1700   # côté max d'une page, en pixels : lisible à l'écran, léger en Mo


def images_to_pdf(files, name='photos'):
    """files : liste de fichiers image (ordre = ordre des pages). Retourne un ContentFile PDF."""
    from PIL import Image, ImageOps
    pages = []
    for f in files:
        f.seek(0)
        img = ImageOps.exif_transpose(Image.open(f))   # photos de téléphone : bon sens
        img.thumbnail((PAGE_SIDE, PAGE_SIDE))
        if img.mode in ('RGBA', 'LA', 'P'):
            bg = Image.new('RGB', img.size, 'white')
            bg.paste(img.convert('RGBA'), mask=img.convert('RGBA').split()[-1])
            img = bg
        pages.append(img.convert('RGB'))
    buf = io.BytesIO()
    pages[0].save(buf, format='PDF', save_all=True, append_images=pages[1:], resolution=150, quality=72)
    base = os.path.splitext(os.path.basename(name))[0] or 'photos'
    return ContentFile(buf.getvalue(), name=f'{base}.pdf')
