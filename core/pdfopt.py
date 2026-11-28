"""
Compression automatique des PDF envoyés (cours scannés, photos de diapositives).

Pourquoi : le stockage gratuit est limité. Les contributeurs ne compressent pas toujours,
donc le site le fait à leur place, une seule fois, à l'envoi.

Principe : on réduit la résolution des images (≈150 DPI, largement suffisant sur téléphone)
et on les recompresse en JPEG. Le texte reste net.

Sécurité : l'original est conservé si
  - la compression échoue ou dépasse le délai (aucune erreur visible pour le contributeur),
  - le gain est inférieur à PDF_MIN_GAIN_PERCENT,
  - le résultat n'est pas un PDF valide ou a un nombre de pages différent.

Moteurs (le premier disponible est utilisé) : Ghostscript (`gs`) puis PyMuPDF.
Le travail se fait dans un sous-processus : un gros fichier ne peut pas bloquer ni
faire planter le serveur web.
"""
import logging
import os
import shutil
import subprocess
import sys
import tempfile

from django.conf import settings
from django.core.files.base import ContentFile

log = logging.getLogger(__name__)


def _opt(name, default):
    return getattr(settings, name, default)


def _gs_path():
    for name in ('gs', 'gswin64c', 'gswin32c'):
        found = shutil.which(name)
        if found:
            return found
    return None


def _has_pymupdf():
    try:
        import pymupdf  # noqa: F401
        return True
    except Exception:
        return False


def engine():
    if _gs_path():
        return 'ghostscript'
    if _has_pymupdf():
        return 'pymupdf'
    return None


def _run_ghostscript(src, dst, timeout):
    cmd = [_gs_path(), '-sDEVICE=pdfwrite', '-dCompatibilityLevel=1.5', '-dPDFSETTINGS=/ebook',
           '-dNOPAUSE', '-dBATCH', '-dQUIET', '-dDetectDuplicateImages=true',
           f'-sOutputFile={dst}', src]
    return subprocess.run(cmd, capture_output=True, timeout=timeout).returncode == 0


def _run_pymupdf(src, dst, timeout):
    code = (
        'import sys, pymupdf\n'
        'd = pymupdf.open(sys.argv[1])\n'
        'if d.needs_pass or d.is_encrypted: sys.exit(3)\n'
        '# cible 140 (et non 150) : la réduction se fait par facteur entier, 300 DPI -> 150 DPI effectifs\n'
        'd.rewrite_images(dpi_threshold=170, dpi_target=140, quality=72)\n'
        'd.save(sys.argv[2], garbage=3, deflate=True)\n'
    )
    return subprocess.run([sys.executable, '-c', code, src, dst], capture_output=True, timeout=timeout).returncode == 0


def _pages(path):
    try:
        import pymupdf
        with pymupdf.open(path) as d:
            return d.page_count
    except Exception:
        return None


def _looks_like_pdf(path):
    try:
        with open(path, 'rb') as f:
            if f.read(5) != b'%PDF-':
                return False
            f.seek(-1024, os.SEEK_END) if os.path.getsize(path) > 1024 else f.seek(0)
            return b'%%EOF' in f.read()
    except OSError:
        return False


def compress_bytes(data):
    """Retourne (octets, moteur, gain %) ; octets=None si on garde l'original."""
    if not _opt('PDF_COMPRESS', True) or len(data) < _opt('PDF_MIN_SIZE_KB', 500) * 1024:
        return None, None, 0
    eng = engine()
    if not eng:
        return None, None, 0
    timeout = _opt('PDF_TIMEOUT_SECONDS', 25)
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = os.path.join(tmp, 'in.pdf'), os.path.join(tmp, 'out.pdf')
        with open(src, 'wb') as f:
            f.write(data)
        try:
            ok = _run_ghostscript(src, dst, timeout) if eng == 'ghostscript' else _run_pymupdf(src, dst, timeout)
        except subprocess.TimeoutExpired:
            log.warning('Compression PDF : délai dépassé, original conservé.')
            return None, eng, 0
        except Exception:
            log.exception('Compression PDF : erreur, original conservé.')
            return None, eng, 0
        if not ok or not os.path.exists(dst) or not _looks_like_pdf(dst):
            return None, eng, 0
        before, after = _pages(src), _pages(dst)
        if before is not None and before != after:
            log.warning('Compression PDF : nombre de pages différent, original conservé.')
            return None, eng, 0
        gain = (len(data) - os.path.getsize(dst)) / len(data) * 100
        if gain < _opt('PDF_MIN_GAIN_PERCENT', 10):
            return None, eng, gain
        with open(dst, 'rb') as f:
            return f.read(), eng, gain


def optimize_pdf(uploaded):
    """Comme optimize_image : renvoie un ContentFile compressé, ou le fichier d'origine."""
    try:
        uploaded.seek(0)
        data = uploaded.read()
        uploaded.seek(0)
        new, _eng, _gain = compress_bytes(data)
        if new is None:
            return uploaded
        return ContentFile(new, name=os.path.basename(uploaded.name))
    except Exception:
        log.exception('Compression PDF : erreur inattendue, original conservé.')
        try:
            uploaded.seek(0)
        except Exception:
            pass
        return uploaded


def is_pdf_name(name):
    return (name or '').lower().endswith('.pdf')
