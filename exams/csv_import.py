"""Import de questions depuis un fichier CSV (par exemple écrit par une IA à partir d'un cours).

Format (première ligne = en-têtes, virgule OU point-virgule, UTF-8 ; Excel accepté) :

    question, a, b, c, d, e, f, g, h, correct, points, explication, notation, chapitre

- `question` et au moins 2 propositions (colonnes a à h) sont obligatoires ;
- `correct` : la ou les lettres justes, séparées par un espace, une virgule ou un point-virgule (ex. « A C ») ;
- `points` (facultatif, 1 à 20, défaut 1) ; `explication` (facultatif) ;
- `notation` (facultatif) : vide / « global » = réglage global, « strict » ou « souple » ;
- `chapitre` (facultatif) : chapitre de la question (sert aux analyses de points faibles).

Tout ou rien : à la moindre erreur, RIEN n'est importé et chaque ligne fautive est expliquée.
"""
import csv
import io
import re

from django.db import transaction

from .forms import MAX_CHOICES
from .models import Chapter, Choice, Question

MAX_BYTES = 1024 * 1024
MAX_ROWS = 500
LETTERS = 'abcdefgh'[:MAX_CHOICES]
TEMPLATE = (
    'question,a,b,c,d,e,f,g,h,correct,points,explication,notation,chapitre\n'
    '"Quels sont les vecteurs du paludisme ?",Anopheles,Aedes,Culex,Glossina,,,,,A,1,'
    '"Le paludisme est transmis par l\'anophèle femelle.",,Cycle du parasite\n'
    '"Parmi ces signes, lesquels évoquent un neuropaludisme ?","Coma","Convulsions","Éruption cutanée","Hépatomégalie isolée",,,,,"A, B",2,'
    '"Coma et convulsions sont des critères de gravité.",souple,Formes graves\n'
)
MODE_WORDS = {'': 'inherit', 'global': 'inherit', 'inherit': 'inherit', 'strict': 'strict', 'souple': 'soft', 'soft': 'soft'}


def _norm(h):
    h = (h or '').strip().lower().replace('﻿', '')
    return {'explication': 'explanation', 'explanation': 'explanation', 'réponses': 'correct', 'reponses': 'correct',
            'bonnes réponses': 'correct', 'bonne réponse': 'correct', 'correct': 'correct',
            'points': 'points', 'notation': 'mode', 'question': 'question', 'énoncé': 'question', 'enonce': 'question',
            'chapitre': 'chapter', 'chapter': 'chapter'}.get(h, h)


def parse(upload):
    """Lit le fichier. Retourne (lignes valides, erreurs). Aucune écriture en base."""
    errors, rows = [], []
    raw = upload.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        return [], ['Fichier trop lourd (1 Mo maximum).']
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        try:
            text = raw.decode('cp1252')  # export Excel Windows
        except UnicodeDecodeError:
            return [], ["Impossible de lire le fichier : enregistre-le en UTF-8."]
    if '\x00' in text:
        return [], ["Ce fichier n'est pas un CSV texte (Excel .xlsx ? Enregistre-le en « CSV UTF-8 »)."]
    sample = text[:4096]
    delimiter = ';' if sample.count(';') > sample.count(',') else ','
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        header = [_norm(h) for h in next(reader)]
    except StopIteration:
        return [], ['Le fichier est vide.']
    if 'question' not in header or 'correct' not in header:
        return [], ["Il manque les colonnes « question » et « correct » sur la première ligne."]
    if sum(1 for h in header if h in LETTERS) < 2:
        return [], ['Il faut au moins les colonnes de propositions « a » et « b ».']
    for n, cells in enumerate(reader, start=2):
        if not any((c or '').strip() for c in cells):
            continue
        if len(rows) >= MAX_ROWS:
            errors.append(f'Trop de questions (maximum {MAX_ROWS} par fichier).')
            break
        row = {h: (cells[i].strip() if i < len(cells) else '') for i, h in enumerate(header)}
        problem = _check(row)
        if isinstance(problem, str):
            errors.append(f'Ligne {n} : {problem}')
        else:
            rows.append(problem)
    if not rows and not errors:
        errors.append('Aucune question trouvée.')
    return rows, errors


def _check(row):
    text = row.get('question', '')
    if not text:
        return "l'énoncé est vide."
    if len(text) > 5000:
        return "l'énoncé est trop long."
    choices = [(i, row.get(l, '')) for i, l in enumerate(LETTERS) if row.get(l, '')]
    if len(choices) < 2:
        return 'il faut au moins 2 propositions.'
    if any(len(t) > 500 for _, t in choices):
        return 'une proposition dépasse 500 caractères.'
    letters = [x.lower() for x in re.split(r'[\s,;/+&]+', row.get('correct', '')) if x]
    if not letters:
        return 'la colonne « correct » est vide.'
    available = {LETTERS[i] for i, _ in choices}
    unknown = [x for x in letters if x not in available]
    if unknown:
        return f"réponse(s) juste(s) « {', '.join(unknown).upper()} » sans proposition correspondante."
    correct = set(letters)
    if len(correct) == len(choices):
        return 'toutes les propositions sont justes, vérifie.'
    raw_points = row.get('points', '') or '1'
    if not raw_points.isdigit() or not 1 <= int(raw_points) <= 20:
        return 'les points doivent être un entier de 1 à 20.'
    mode = MODE_WORDS.get(row.get('mode', '').lower())
    if mode is None:
        return "la notation doit être vide, « strict » ou « souple »."
    return {'text': text, 'points': int(raw_points), 'explanation': row.get('explanation', '')[:5000], 'mode': mode, 'chapter': ' '.join(row.get('chapter', '').split())[:100],
            'choices': [(t, LETTERS[i] in correct) for i, t in choices]}


def import_rows(exam, rows):
    """Tout ou rien : création dans une seule transaction. Les questions importées sont dans un examen BROUILLON."""
    with transaction.atomic():
        start = exam.questions.count()
        for offset, r in enumerate(rows):
            q = Question.objects.create(exam=exam, position=start + offset, text=r['text'], points=r['points'],
                                        explanation=r['explanation'], grading_mode=r['mode'],
                                        chapter=Chapter.get_or_create_for(exam.subject, r.get('chapter'), grade=exam.grade_level))
            Choice.objects.bulk_create([Choice(question=q, text=t, is_correct=ok, position=i)
                                        for i, (t, ok) in enumerate(r['choices'])])
    return len(rows)
