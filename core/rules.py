"""Règles métier chiffrées, à un seul endroit.

Toutes les valeurs sont des ENTIERS (pas de décimaux : pas d'erreur d'arrondi sur l'argent).
Valeurs reprises de l'ancien DECEL ; modifie-les ici, jamais dans les vues.
"""

# --- Monnaie (DC) ---
CREATOR_COMMISSION_PERCENT = 75       # part du prix versée au créateur lors d'une vente
MAX_TRANSACTION_DC = 1_000_000        # garde-fou : refuse tout montant absurde

# --- Récompenses (utilisées par les phases suivantes) ---
EXAM_REWARD_DC = 5                    # DC pour un examen réussi
EXAM_REWARD_MIN_SCORE = 50            # score minimal (%) pour toucher la récompense
EXAM_REWARD_MIN_IMPROVEMENT = 10      # points de % à gagner sur sa meilleure note récompensée pour être payé à nouveau
EXAM_REWARD_MAX_PER_EXAM = 3          # récompenses maximum par élève et par examen
EXAM_REWARD_MIN_QUESTIONS = 5         # un examen trop court ne rapporte pas de DC (anti-abus)
EXAM_REWARD_DAILY_CAP_DC = 20         # DC maximum gagnés par jour avec les examens
DAILY_BONUS_DC = 5                    # bonus de connexion quotidien
DAILY_BONUS_STREAK_CAP = 10           # la série s'ajoute au bonus, plafonnée à 10
STREAK_SHIELD_COST_DC = 100
STREAK_SHIELD_DAYS = 7
REFERRAL_REWARD_DC = 50               # pour le parrain
REFERRED_REWARD_DC = 25               # pour le filleul
REFERRAL_MAX_REWARDED = 20            # un parrain touche la prime pour 20 filleuls au maximum (anti-abus)
XP_DAILY_CHALLENGE = 30               # XP du défi du jour : passer au moins un examen dans la journée
WEEKLY_GOAL_EXAMS = 3                 # objectif de la semaine : 3 examens passés

# --- Expérience (XP) ---
XP_COURSE_READ = 20
XP_TD_COMPLETED = 40
XP_CORRECTION_READ = 10
XP_LEVEL_BASE = 100                   # niveau n atteint à 100 x (n-1)^2 XP
LEADERBOARD_SIZE = 20
XP_PER_CORRECT_ANSWER = 10            # valeur par défaut d'un examen
XP_PENALTY_PER_WRONG_ANSWER = 5
EXAM_DEFAULT_PASSING_SCORE = 60
