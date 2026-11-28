"""Catalogue des badges. Ajouter un badge = une ligne ici (+ un test)."""

BADGES = [
    # code, nom, description, icône, condition sur les statistiques
    ('first_read', 'Premier pas', 'Terminer un premier cours ou TD', 'fa-lightbulb', lambda s: s['completions'] >= 1),
    ('reader_10', 'Lecteur assidu', 'Terminer 10 cours ou TD', 'fa-book-open', lambda s: s['completions'] >= 10),
    ('first_exam', 'Premier examen', 'Remettre un premier examen', 'fa-pen', lambda s: s['attempts'] >= 1),
    ('first_pass', 'Réussi !', 'Réussir un examen', 'fa-check-circle', lambda s: s['passed'] >= 1),
    ('perfect', 'Sans faute', 'Obtenir 100 % à un examen', 'fa-star', lambda s: s['perfect'] >= 1),
    ('streak_3', 'Sur la lancée', '3 jours d\'affilée', 'fa-fire', lambda s: s['streak_best'] >= 3),
    ('streak_7', 'Une semaine !', '7 jours d\'affilée', 'fa-bolt', lambda s: s['streak_best'] >= 7),
    ('level_5', 'Niveau 5', 'Atteindre le niveau 5', 'fa-trophy', lambda s: s['level'] >= 5),
]
BY_CODE = {b[0]: b for b in BADGES}
