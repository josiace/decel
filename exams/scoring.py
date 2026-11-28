"""Notation d'une question à choix multiples : UN SEUL endroit pour la règle.

Les points sont comptés en DEMI-POINTS (entiers) : une question de 3 points vaut 6 demi-points
au maximum, la moitié vaut 3. Aucun nombre décimal, donc aucune erreur d'arrondi dans les totaux.

Modes :
- strict (tout ou rien) : exactement les bonnes réponses -> tout ; sinon 0.
- souple : exactement les bonnes réponses -> tout ; une partie des bonnes réponses et AUCUNE
  fausse -> la moitié ; sinon 0.

Réglage effectif d'une question : son choix propre s'il existe, sinon le réglage global.
"""

STRICT = 'strict'
SOFT = 'soft'
INHERIT = 'inherit'
MODES = (STRICT, SOFT)


def effective_mode(question_mode, global_mode):
    """Choix de la question s'il est précis, sinon réglage global (par défaut : strict)."""
    if question_mode in MODES:
        return question_mode
    return global_mode if global_mode in MODES else STRICT


def score_question(selected, correct, points, mode):
    """Retourne la note en demi-points (entier). `selected` et `correct` : ensembles d'identifiants."""
    if mode not in MODES:
        raise ValueError(f'Mode de notation inconnu : {mode!r}')
    if isinstance(points, bool) or not isinstance(points, int) or points < 0:
        raise ValueError('Les points doivent être un entier positif ou nul.')
    selected, correct = set(selected), set(correct)
    if not correct:
        raise ValueError("Une question doit avoir au moins une bonne réponse.")
    full = points * 2
    if selected == correct:
        return full
    if mode == SOFT and selected and selected < correct:  # partie des bonnes, aucune fausse
        return points
    return 0
