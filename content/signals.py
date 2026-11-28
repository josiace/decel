from django.dispatch import Signal

# Envoyé UNE seule fois quand un utilisateur termine un contenu (la phase « motivation » s'y branchera
# pour donner de l'XP, sans que cette app ait besoin de la connaître).
content_completed = Signal()
