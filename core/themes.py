"""Thèmes de couleurs : liste des couleurs modifiables, valeurs d'origine, contrôle de lisibilité, CSS.

Une « couleur » (jeton) a une valeur en mode clair et une en mode sombre. L'administrateur les modifie
toutes (page Thèmes) ; un abonné peut choisir un thème prêt et changer la couleur d'accent.
Seules des couleurs #RRGGBB validées entrent dans le CSS : rien d'autre ne peut y être injecté.
"""
import re

HEX_RE = re.compile(r'^#[0-9A-Fa-f]{6}$')

# (clé, libellé, aide, variables CSS alimentées, clair, sombre)
GROUP_SURFACES = 'Fonds, textes et bordures'
GROUP_BRAND = 'Couleurs de la marque'
GROUP_STATES = 'Messages et liens'
GROUP_TYPES = 'Types de contenu (communs à tous les thèmes)'

TOKENS = [
    # Fonds, textes, bordures
    ('bg', 'Fond des pages', GROUP_SURFACES, ['--bg'], '#F4F6FF', '#080D28'),
    ('surface', 'Fond des cartes', GROUP_SURFACES, ['--surface', '--bg-white'], '#FFFFFF', '#101845'),
    ('surface-2', 'Fond secondaire (zones grisées, onglets)', GROUP_SURFACES, ['--surface-2'], '#E9EDFB', '#17216A'),
    ('border', 'Bordure', GROUP_SURFACES, ['--border'], '#C0CAEA', '#2B3A85'),
    ('border-light', 'Bordure discrète', GROUP_SURFACES, ['--border-light'], '#DCE2F5', '#243172'),
    ('text', 'Texte principal', GROUP_SURFACES, ['--text'], '#0B1236', '#EAF0FF'),
    ('text-secondary', 'Texte secondaire', GROUP_SURFACES, ['--text-secondary'], '#3A4577', '#B9C6F0'),
    ('text-muted', 'Texte discret', GROUP_SURFACES, ['--text-muted'], '#566190', '#8FA0D0'),
    ('ink', 'Bandeaux et en-têtes sombres', GROUP_SURFACES, ['--ink', '--ink-2'], '#0B1236', '#0B1236'),
    # Marque
    ('primary', 'Boutons principaux', GROUP_BRAND, ['--cobalt', '--primary'], '#2A4BDB', '#3A6FEA'),
    ('primary-dark', 'Boutons principaux au survol', GROUP_BRAND, ['--cobalt-dark', '--primary-dark'], '#1F3AAE', '#2F5BCB'),
    ('primary-end', 'Boutons principaux : fin du dégradé', GROUP_BRAND, ['--primary-end'], '#5B3FD6', '#6A4DF0'),
    ('on-primary', 'Texte sur les boutons principaux', GROUP_BRAND, ['--on-primary'], '#FFFFFF', '#FFFFFF'),
    ('accent', "Couleur d'accent (onglet actif, pastille DC, repères)", GROUP_BRAND, ['--gold', '--accent-color'], '#2A4BDB', '#6FA0FF'),
    ('accent-deep', "Accent foncé (survol, texte d'accent)", GROUP_BRAND, ['--gold-deep'], '#1F3AAE', '#9DBEFF'),
    ('on-accent', "Texte sur l'accent", GROUP_BRAND, ['--on-accent'], '#FFFFFF', '#06122E'),
    # Messages et liens
    ('link', 'Liens', GROUP_STATES, ['--link'], '#1F3FA0', '#A9BDFF'),
    ('link-hover', 'Liens au survol', GROUP_STATES, ['--link-hover'], '#142C75', '#D2DCFF'),
    ('success', 'Succès', GROUP_STATES, ['--success', '--success-dark'], '#0B7A5A', '#3DDC97'),
    ('danger', 'Erreur', GROUP_STATES, ['--danger'], '#B42318', '#FF6B78'),
    ('warning', 'Avertissement', GROUP_STATES, ['--warning'], '#B45309', '#FFB020'),
    ('info', 'Information', GROUP_STATES, ['--info'], '#2B5C9E', '#7FB0FF'),
    # Types de contenu
    ('kind-course', 'Cours', GROUP_TYPES, ['--kc-course'], '#2A4BDB', '#4F8CFF'),
    ('kind-td', 'TD', GROUP_TYPES, ['--kc-td'], '#B45309', '#FFB020'),
    ('kind-summary', 'Résumé', GROUP_TYPES, ['--kc-summary'], '#7A35A8', '#B58BFF'),
    ('kind-past_paper', 'Ancien sujet', GROUP_TYPES, ['--kc-past_paper'], '#0B7A6B', '#1FC8B4'),
    ('kind-exam', 'Examen', GROUP_TYPES, ['--kc-exam'], '#C2410C', '#FF7A2F'),
    ('kind-correction', 'Corrigé', GROUP_TYPES, ['--kc-correction'], '#15803D', '#3DDC97'),
    ('kind-video', 'Vidéo', GROUP_TYPES, ['--kc-video'], '#BE185D', '#FF6B9D'),
]
TOKEN_KEYS = [t[0] for t in TOKENS]
TYPE_KEYS = [t[0] for t in TOKENS if t[2] == GROUP_TYPES]
DEFAULTS = {
    'light': {t[0]: t[4] for t in TOKENS},
    'dark': {t[0]: t[5] for t in TOKENS},
}
MODE_LABEL = {'light': 'Mode clair', 'dark': 'Mode sombre'}

# Paires (texte, fond, ratio minimal) : en dessous, le texte devient pénible à lire (norme WCAG).
CHECKS = [
    ('text', 'bg', 4.5, 'Le texte principal est illisible sur le fond des pages'),
    ('text', 'surface', 4.5, 'Le texte principal est illisible sur le fond des cartes'),
    ('text-secondary', 'bg', 4.5, 'Le texte secondaire est illisible sur le fond des pages'),
    ('text-secondary', 'surface', 4.5, 'Le texte secondaire est illisible sur le fond des cartes'),
    ('text-muted', 'bg', 3.0, 'Le texte discret est illisible sur le fond des pages'),
    ('text-muted', 'surface', 3.0, 'Le texte discret est illisible sur le fond des cartes'),
    ('on-primary', 'primary', 4.5, 'Le texte des boutons est illisible sur leur couleur'),
    ('on-primary', 'primary-end', 4.5, 'Le texte des boutons est illisible sur la fin du dégradé'),
    ('on-accent', 'accent', 4.5, "Le texte sur l'accent est illisible"),
    ('accent', 'bg', 3.0, "L'accent ne ressort pas assez sur le fond des pages"),
    ('link', 'bg', 4.5, 'Les liens sont illisibles sur le fond des pages'),
    ('link', 'surface', 4.5, 'Les liens sont illisibles sur le fond des cartes'),
    ('danger', 'surface', 3.0, "La couleur d'erreur est illisible sur le fond des cartes"),
    ('success', 'surface', 3.0, 'La couleur de succès est illisible sur le fond des cartes'),
]


def is_hex(value):
    return isinstance(value, str) and bool(HEX_RE.match(value))


def _rgb(value):
    v = value.lstrip('#')
    return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)


def luminance(value):
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in _rgb(value))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def best_text_on(color):
    """Blanc ou presque noir, selon ce qui se lit le mieux sur `color`."""
    dark, light = '#06122E', '#FFFFFF'
    return light if contrast(light, color) >= contrast(dark, color) else dark


def readable_on(color, background, minimum=4.5):
    """`color` éclaircie ou assombrie par petits pas jusqu'à se lire sur `background` (la teinte est conservée au mieux)."""
    if contrast(color, background) >= minimum:
        return color
    target = '#FFFFFF' if luminance(background) < .4 else '#000000'
    r, g, b = _rgb(color)
    tr, tg, tb = _rgb(target)
    for i in range(1, 21):
        t = i / 20
        mixed = '#%02X%02X%02X' % (round(r + (tr - r) * t), round(g + (tg - g) * t), round(b + (tb - b) * t))
        if contrast(mixed, background) >= minimum:
            return mixed
    return target


def merged(stored, mode):
    """Valeurs d'un mode : celles de la base, complétées par les valeurs d'origine."""
    out = dict(DEFAULTS[mode])
    for key, value in (stored or {}).items():
        if key in out and is_hex(value):
            out[key] = value.upper()
    return out


def check_contrast(values, mode):
    """Liste des problèmes de lisibilité d'un mode (liste vide = tout est lisible)."""
    problems = []
    for fg, bg, minimum, message in CHECKS:
        ratio = contrast(values[fg], values[bg])
        if ratio < minimum:
            problems.append(f'{MODE_LABEL[mode]} : {message} (contraste {ratio:.1f}, minimum {minimum:g}).')
    return problems


def _rgba(color, alpha):
    r, g, b = _rgb(color)
    return f'rgba({r},{g},{b},{alpha})'


def _vars(values, mode):
    css = {}
    for key, _label, _group, names, _l, _d in TOKENS:
        for name in names:
            css[name] = values[key]
    tint = .16 if mode == 'dark' else .12
    css['--primary-50'] = _rgba(values['accent'], .12)
    css['--primary-100'] = _rgba(values['accent'], .2)
    css['--primary-light'] = values['accent-deep']
    css['--gold-50'] = _rgba(values['accent'], .12)
    for key in TYPE_KEYS:
        name = key.split('-', 1)[1]
        css[f'--kind-{name}'] = _rgba(values[key], tint)
    css['--accent-rgb'] = ','.join(str(c) for c in _rgb(values['accent']))
    css['--surface-rgb'] = ','.join(str(c) for c in _rgb(values['surface']))
    css['--glow'] = f'radial-gradient(120% 90% at 100% 0%, {_rgba(values["accent"], .16)} 0%, {_rgba(values["accent"], 0)} 55%)'
    css['--champagne'] = f'linear-gradient(135deg, {values["accent"]} 0%, {values["accent"]} 100%)'
    return css


def _block(selector, css):
    return selector + '{' + ';'.join(f'{k}:{v}' for k, v in css.items()) + '}'


def build_css(light, dark, accent=None):
    """CSS des deux modes. `accent` (couleur choisie par un abonné) remplace l'accent si elle reste lisible."""
    light, dark = merged(light, 'light'), merged(dark, 'dark')
    if accent and is_hex(accent):
        for values in (light, dark):
            # la couleur choisie est utilisée telle quelle (boutons, repères) ; le texte coloré en est une
            # version adaptée si besoin, pour que rien ne devienne illisible : on n'impose aucune couleur à personne.
            values['accent'] = accent.upper()
            values['on-accent'] = best_text_on(accent)
            values['accent-deep'] = readable_on(accent.upper(), values['bg'])
    return _block(':root', _vars(light, 'light')) + _block('[data-theme="dark"]', _vars(dark, 'dark'))


def accent_problems(light, dark, accent):
    """Une couleur d'accent personnelle doit ressortir sur le fond des deux modes."""
    problems = []
    for mode, stored in (('light', light), ('dark', dark)):
        values = merged(stored, mode)
        if contrast(accent, values['bg']) < 3.0 or contrast(accent, values['surface']) < 3.0:
            problems.append(f'Cette couleur ne ressort pas assez sur le fond du {MODE_LABEL[mode].lower()}.')
    return problems
