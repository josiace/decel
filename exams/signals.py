from django.dispatch import Signal

# Envoyé UNE fois, quand une tentative vient d'être remise (jamais pour un simple rejeu).
exam_submitted = Signal()
