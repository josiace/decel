"""Vidéos YouTube : on garde seulement l'identifiant, la vidéo reste chez YouTube (le créateur garde ses vues)."""
import re
from urllib.parse import parse_qs, urlparse

ID_RE = re.compile(r'^[A-Za-z0-9_-]{11}$')
HOSTS = {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtube-nocookie.com', 'www.youtube-nocookie.com', 'youtu.be'}


def parse_youtube(url):
    """Retourne l'identifiant (11 caractères) d'un lien YouTube, ou None. Accepte watch?v=, youtu.be/, /shorts/, /embed/, /live/."""
    raw = (url or '').strip()
    if raw and '://' not in raw:
        raw = 'https://' + raw
    try:
        u = urlparse(raw)
    except ValueError:
        return None
    if u.scheme not in ('http', 'https') or (u.hostname or '').lower() not in HOSTS:
        return None
    host = u.hostname.lower()
    if host == 'youtu.be':
        cand = u.path.strip('/').split('/')[0]
    else:
        parts = [p for p in u.path.split('/') if p]
        if parts and parts[0] in ('shorts', 'embed', 'live', 'v') and len(parts) > 1:
            cand = parts[1]
        else:
            cand = (parse_qs(u.query).get('v') or [''])[0]
    return cand if ID_RE.match(cand or '') else None
