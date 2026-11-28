"""Remplit l'application de données de TEST : facultés, classes, matières, chapitres, cours, TD, examens, comptes.

    python manage.py seed_demo            # crée (ou complète) les données de test
    python manage.py seed_demo --reset    # supprime d'abord les contenus et examens de test, puis les recrée

Tout est marqué « [TEST] » pour être retrouvé et supprimé facilement. On peut relancer la commande sans doublons.
Sur un site en ligne (DEBUG désactivé) il faut ajouter --force : les comptes de test ont un mot de passe connu de tous.
"""
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

PASSWORD = 'Demo-pass-123'
TAG = '[TEST] '

# faculté -> classes ; (faculté, classe) -> matières -> chapitres
TRACKS = {'Médecine': ['2e année', '3e année'], 'Pharmacie': ['2e année']}
PLAN = {
    ('Médecine', '3e année'): {
        'Pharmacologie': ['Généralités', 'Antibiotiques', 'Antipaludiques'],
        'Parasitologie': ['Paludisme', 'Helminthiases'],
        'Sémiologie neurologique': ['Examen des nerfs crâniens'],
    },
    ('Médecine', '2e année'): {'Anatomie': ['Le membre supérieur', 'Le cœur'], 'Physiologie': ['Le rein']},
    ('Pharmacie', '2e année'): {'Chimie thérapeutique': ['Les bêta-lactamines']},
}

LESSON = ("{ch} — {subj}\n\nObjectifs\n- Comprendre les notions clés du chapitre.\n- Savoir les appliquer à un cas clinique.\n\n"
          "1. Définitions\nTexte d'exemple pour tester l'affichage d'une leçon dans l'application : titres, listes et paragraphes.\n\n"
          "2. Mécanisme\nUn deuxième paragraphe plus long, pour vérifier la lecture sur téléphone, le défilement et la lisibilité des couleurs "
          "en mode clair comme en mode sombre.\n\n3. À retenir\n- Premier point.\n- Deuxième point.\n- Troisième point.")

QCM = [
    ("Quelle molécule appartient à la famille des bêta-lactamines ?", ['Amoxicilline', 'Gentamicine', 'Ciprofloxacine', 'Doxycycline'], [0],
     "L'amoxicilline est une pénicilline : elle possède un cycle bêta-lactame."),
    ("Quel antibiotique est un aminoside ?", ['Ceftriaxone', 'Gentamicine', 'Azithromycine', 'Métronidazole'], [1], "La gentamicine est un aminoside."),
    ("Parmi ces propositions, lesquelles sont des effets indésirables des aminosides ?", ['Néphrotoxicité', 'Ototoxicité', 'Photosensibilisation', 'Hépatite cholestatique'], [0, 1],
     "Les aminosides sont néphrotoxiques et ototoxiques."),
    ("Le paludisme est transmis par :", ["La piqûre d'un anophèle femelle", "L'eau contaminée", "Un contact cutané", "L'air"], [0], "Par l'anophèle femelle."),
    ("Quel traitement est recommandé en première intention du paludisme simple à P. falciparum ?", ['Une combinaison à base d\'artémisinine', 'La quinine seule', 'La chloroquine seule', 'Aucun traitement'], [0],
     "Les CTA (combinaisons thérapeutiques à base d'artémisinine) sont le traitement de première intention."),
]


class Command(BaseCommand):
    help = "Crée des données de test (facultés, matières, chapitres, cours, TD, examens, comptes)."

    def add_arguments(self, parser):
        parser.add_argument('--reset', action='store_true', help='Supprime les données de test créées par cette commande, puis les recrée.')
        parser.add_argument('--force', action='store_true', help='Autorise la commande sur un site en ligne (DEBUG désactivé).')

    def handle(self, *args, **opts):
        if not settings.DEBUG and not opts['force']:
            raise CommandError("DEBUG est désactivé : ce site semble en ligne. Ajoute --force si tu veux vraiment créer ces données de test.")
        if opts['reset']:
            self._reset()
        self._seed()

    # ---- suppression ----
    def _reset(self):
        from content.models import Content
        from exams.models import Attempt, Exam
        Attempt.objects.filter(exam__title__startswith=TAG).delete()
        Content.objects.filter(title__startswith=TAG).delete()
        Exam.objects.filter(title__startswith=TAG).delete()
        self.stdout.write('Contenus et examens de test supprimés (les comptes de test sont conservés : ils ont un portefeuille).')

    # ---- création ----
    def _seed(self):
        from accounts.models import ContributorProfile, User
        from billing.models import SubscriptionPeriod
        from catalog.models import Country, GradeLevel, Subject, Track
        from content.models import Content
        from exams.models import Chapter, Choice, Exam, Question
        from wallet import services as wallet

        def user(email, first, last, **extra):
            u, created = User.objects.get_or_create(email=email, defaults=dict(first_name=first, last_name=last, **extra))
            if created:
                u.set_password(PASSWORD)
                u.save()
            return u

        mali, _ = Country.objects.get_or_create(code='ML', defaults={'name': 'Mali'})
        admin = user('demo-admin@decel.test', 'Awa', 'Admin', is_staff=True, is_superuser=True)
        contrib = user('demo-contrib@decel.test', 'Moussa', 'Contributeur', country=mali)
        ContributorProfile.objects.get_or_create(user=contrib, defaults={'is_trusted': True})
        grades = {}
        for t_order, (tname, classes) in enumerate(TRACKS.items()):
            track, _ = Track.objects.get_or_create(name=tname, defaults={'order': t_order})
            for g_order, gname in enumerate(classes):
                g = GradeLevel.objects.filter(name=gname, track=track).first() or GradeLevel.objects.create(name=gname, track=track, order=g_order)
                grades[(tname, gname)] = g
        eleve = user('demo-eleve@decel.test', 'Fanta', 'Élève', country=mali, grade_level=grades[('Médecine', '3e année')])
        abonne = user('demo-abonne@decel.test', 'Ibrahim', 'Abonné', country=mali, grade_level=grades[('Médecine', '3e année')])
        now = timezone.now()
        if not SubscriptionPeriod.objects.filter(user=abonne, ends_at__gt=now).exists():
            SubscriptionPeriod.objects.create(user=abonne, plan_name='Mensuel (test)', starts_at=now - timedelta(days=1), ends_at=now + timedelta(days=29))
        for u in (eleve, abonne):
            if wallet.get_balance(u) == 0:
                wallet.credit(u, 100, 'bonus', 'Crédit de test', idempotency_key=f'seed-demo-{u.pk}')

        n_content = n_exam = 0
        first_exam = None
        for (tname, gname), subjects in PLAN.items():
            grade = grades[(tname, gname)]
            for sname, chapters in subjects.items():
                subj, _ = Subject.objects.get_or_create(name=sname)
                for number, cname in enumerate(chapters, 1):
                    ch, _ = Chapter.objects.get_or_create(subject=subj, grade_level=grade, name=cname, defaults={'number': number, 'created_by': admin})
                    base = dict(subject=subj, grade_level=grade, country=mali, chapter=ch, author=contrib,
                                status=Content.Status.PUBLISHED, published_at=now)
                    body = LESSON.format(ch=cname, subj=sname)
                    course, c1 = Content.objects.get_or_create(title=f'{TAG}Cours : {cname}', kind='course', defaults=dict(
                        base, body=body, description=f'Cours de {sname} sur « {cname} ».'))
                    _, c2 = Content.objects.get_or_create(title=f'{TAG}Résumé : {cname}', kind='summary', defaults=dict(
                        base, body='À retenir\n- Point 1\n- Point 2\n- Point 3', course=course))
                    td, c3 = Content.objects.get_or_create(title=f'{TAG}TD : {cname}', kind='td', defaults=dict(
                        base, body='Exercice 1. Énoncé d\'exemple.\nExercice 2. Cas clinique d\'exemple.', price_dc=20 if number == 2 else 0, course=course))
                    _, c4 = Content.objects.get_or_create(title=f'{TAG}Corrigé : {cname}', kind='correction', defaults=dict(
                        base, body='Correction détaillée de l\'exercice 1 et de l\'exercice 2.', td=td))
                    n_content += sum((c1, c2, c3, c4))
                    exam, e1 = Exam.objects.get_or_create(title=f'{TAG}QCM {cname}', defaults=dict(
                        subject=subj, grade_level=grade, country=mali, chapter=ch, author=contrib, course=course,
                        duration_minutes=10, passing_percent=60, status=Exam.Status.PUBLISHED, published_at=now))
                    if e1:
                        n_exam += 1
                        for pos, (text, choices, right, expl) in enumerate(QCM, 1):
                            q = Question.objects.create(exam=exam, position=pos, text=text, explanation=expl, chapter=ch)
                            for cpos, ctext in enumerate(choices):
                                Choice.objects.create(question=q, position=cpos, text=ctext, is_correct=cpos in right)
                    first_exam = first_exam or exam
                if (tname, gname) == ('Médecine', '3e année'):
                    Content.objects.get_or_create(title=f'{TAG}Sujet {sname} 2024', kind='past_paper', defaults=dict(
                        subject=subj, grade_level=grade, country=mali, author=contrib, status=Content.Status.PUBLISHED, published_at=now,
                        body='Sujet d\'examen d\'exemple.', academic_year='2023-2024', session='1'))
        # un dernier chapitre ouvert pour tester « Reprendre »
        ch = Chapter.objects.filter(name='Antibiotiques').first()
        if ch:
            User.objects.filter(pk__in=[eleve.pk, abonne.pk]).update(last_chapter=ch, last_chapter_at=now)
        # deux anciens passages d'examen pour voir le bloc « À réviser » de l'accueil
        from exams.models import Attempt
        for chapter_name, got, days in (('Antibiotiques', 4, 1), ('Paludisme', 9, 6)):
            exam = Exam.objects.filter(title=f'{TAG}QCM {chapter_name}').first()
            if exam and not Attempt.objects.filter(user=eleve, exam=exam).exists():
                Attempt.objects.create(user=eleve, exam=exam, status=Attempt.Status.SUBMITTED, score_half=got, max_half=10,
                                       submitted_at=now - timedelta(days=days))
        self.stdout.write(self.style.SUCCESS(
            f'Données de test prêtes : {n_content} contenus et {n_exam} examens ajoutés.\n'
            f'Comptes (mot de passe : {PASSWORD}) :\n'
            '  demo-eleve@decel.test    élève, 100 DC\n'
            '  demo-abonne@decel.test   abonné (analyses, thèmes), 100 DC\n'
            '  demo-contrib@decel.test  contributeur de confiance\n'
            '  demo-admin@decel.test    administrateur\n'
            'Pour supprimer les contenus de test : python manage.py seed_demo --reset'))
