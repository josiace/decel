import csv
import io

COLUMNS = ['type', 'matiere', 'pays', 'filiere', 'niveau', 'examen', 'titre', 'chapitre', 'question', 'a', 'b', 'c', 'd', 'e', 'f', 'g', 'h',
           'correct', 'points', 'explication', 'notation', 'duree', 'seuil', 'texte', 'description', 'prix', 'td', 'cours', 'fichier']

_ROWS = [
    dict(type='question', matiere='Parasitologie', filiere='Médecine', niveau='3e année', examen='Paludisme - partiel', chapitre='Cycle du parasite',
         question='Quel est le vecteur du paludisme ?', a='Anopheles', b='Aedes', c='Culex', d='Glossina', correct='A', points='1',
         explication="L'anophèle femelle transmet Plasmodium.", duree='30', seuil='60', cours='Cours de Pr Diallo (PDF)'),
    dict(type='question', examen='Paludisme - partiel', chapitre='Formes graves', question='Signes de gravité du neuropaludisme ?',
         a='Coma', b='Convulsions', c='Eruption', d='Hépatomégalie isolée', correct='A, B', points='2',
         explication='Coma et convulsions sont des critères OMS.', notation='souple'),
    dict(type='cours', matiere='Parasitologie', filiere='Médecine', niveau='3e année', titre='Le cycle du paludisme', prix='0',
         texte="Le cycle comprend une phase chez l'anophèle et une phase chez l'homme...", description='Résumé du cycle'),
    dict(type='cours', matiere='Parasitologie', filiere='Médecine', niveau='3e année', titre='Cours de Pr Diallo (PDF)', prix='50',
         description='PDF du professeur', fichier='cours-diallo.pdf'),
    dict(type='resume', matiere='Parasitologie', filiere='Médecine', niveau='3e année', titre='Résumé : le cycle du paludisme', prix='0',
         texte="À retenir : anophèle femelle, phase hépatique puis érythrocytaire...", cours='Cours de Pr Diallo (PDF)'),
    dict(type='td', matiere='Parasitologie', filiere='Médecine', niveau='3e année', titre='TD 1 - Paludisme', prix='0',
         texte='1) Citez les formes cliniques...', description='TD sur le paludisme', cours='Cours de Pr Diallo (PDF)'),
    dict(type='corrige', matiere='Parasitologie', filiere='Médecine', niveau='3e année', titre='Corrigé du TD 1', prix='20',
         texte='1) Accès simple, grave, ...', td='TD 1 - Paludisme'),
]


def _build():
    out = io.StringIO()
    w = csv.writer(out, lineterminator='\n')
    w.writerow(COLUMNS)
    for r in _ROWS:
        w.writerow([r.get(c, '') for c in COLUMNS])
    return out.getvalue()


TEMPLATE_CSV = _build()

AI_PROMPT = (
    "À partir du cours ci-dessous, produis UN fichier CSV (UTF-8, séparateur virgule, guillemets autour de tout texte contenant "
    "une virgule ou un retour à la ligne). Colonnes exactes, dans cet ordre : "
    "type,matiere,pays,filiere,niveau,examen,titre,chapitre,question,a,b,c,d,e,f,g,h,correct,points,explication,notation,duree,seuil,texte,description,prix,td,cours,fichier. "
    "Lignes possibles : type=question (une question d'examen : remplis examen, question, a à h, correct = lettres justes comme « A, C », "
    "points, explication), type=cours (titre + texte), type=resume (titre + texte : l'essentiel du cours pour réviser sans tout relire, + cours = titre exact du cours résumé), type=td (titre + texte), type=corrige (titre + texte + td = titre exact du TD). "
    "Utilise le même texte dans « examen » pour regrouper les questions d'un même examen. Renseigne « filiere » et « niveau » (année) si le cours les indique. Renseigne « chapitre » pour chaque question ET pour chaque ligne cours, résumé ou td (nom court du chapitre, par exemple « Chapitre 3 - Antibiotiques » ; les contenus du même chapitre portent exactement le même nom). 4 à 5 propositions plausibles par question, "
    "jamais toutes justes ; explication courte et exacte. Dans « cours », sur une ligne td ou sur la première ligne d'un examen, mets le titre exact du cours à lier (laisse vide si tu ne sais pas). Laisse « notation » et « prix » vides sauf indication. "
    "Écris seulement le CSV, rien d'autre."
)
