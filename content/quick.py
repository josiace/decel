"""Dépôt rapide : plusieurs PDF d'un coup qui deviennent de NOUVEAUX contenus (brouillons).

Étape 1 : on choisit le type (cours, TD, résumé, ancien sujet), des réglages par défaut et les fichiers.
Étape 2 : DECEL devine matière, niveau, année, session et cours lié d'après le nom du fichier ;
          un tableau permet de corriger ; rien n'est créé avant la confirmation.
Tout est créé en brouillon, par le même formulaire que la création à la main (mêmes contrôles).
Différence avec « PDF en lot » (attach.py) : celui-ci rattache des fichiers à des contenus qui EXISTENT déjà.
"""
import os
import re
import uuid

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from catalog.models import GradeLevel, Subject
from exams.models import Chapter
from imports.engine import norm_name

from .attach import MAX_BATCH_FILES, _cleanup
from .forms import ContentForm
from .manage import contributor_required
from .models import MAX_PRICE_DC, Content, PendingFile
from .validators import validate_upload

KINDS = {  # adresse -> (type interne, libellé)
    'cours': (Content.Kind.COURSE, 'Cours'),
    'td': (Content.Kind.TD, 'TD'),
    'resume': (Content.Kind.SUMMARY, 'Résumé'),
    'ancien-sujet': (Content.Kind.PAST_PAPER, 'Ancien sujet'),
}

YEAR_RE = re.compile(r'(?<!\d)(20\d{2})\s*[-_/ ]\s*(20\d{2}|\d{2})(?!\d)')
SECOND_RE = re.compile(r'rattrapage|2e session|2eme session|session 2|session2|deuxieme session|seconde session')
FIRST_RE = re.compile(r'1re session|1ere session|1er session|session 1|session1|premiere session|session normale')


def _words(text):
    return re.sub(r'[^a-z0-9]+', ' ', norm_name(text)).strip()


def _contains(haystack, needle):
    """Le texte `needle` apparaît dans `haystack` comme mot(s) entier(s) (pas au milieu d'un mot)."""
    return bool(needle) and f' {needle} ' in f' {haystack} '


def clean_title(filename):
    stem = os.path.splitext(os.path.basename(filename))[0]
    stem = re.sub(r'[_]+', ' ', stem)
    stem = re.sub(r'\s*\(\d+\)\s*$', '', stem)                       # « cours (1) » : copie du navigateur
    stem = re.sub(r'\s*[-–]?\s*copie( de)?\s*$', '', stem, flags=re.I)
    stem = re.sub(r'\s+', ' ', stem).strip(' -')
    return (stem[:1].upper() + stem[1:])[:200]


def detect_year(filename):
    m = YEAR_RE.search(os.path.basename(filename))
    if not m:
        return ''
    a = int(m.group(1))
    b = m.group(2)
    b = int(b) if len(b) == 4 else int(str(a)[:2] + b)
    return f'{a}-{b}' if b == a + 1 else ''


def detect_session(filename):
    t = norm_name(os.path.splitext(os.path.basename(filename))[0]).replace('_', ' ')
    if SECOND_RE.search(t):
        return Content.Session.SECOND
    if FIRST_RE.search(t):
        return Content.Session.FIRST
    return ''


def best_match(filename, items, label=lambda x: x.name):
    """L'élément (matière, niveau, cours…) dont le nom figure dans le nom du fichier ; le plus long gagne ; None si égalité."""
    stem = _words(os.path.splitext(os.path.basename(filename))[0])
    scored = sorted(((len(w), it) for it in items if len(w := _words(label(it))) >= 3 and _contains(stem, w)),
                    key=lambda x: -x[0])
    if not scored:
        return None
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return None
    return scored[0][1]


CHAPTER_RE = re.compile(r'(?<![a-z])(?:chapitre|chap|ch)[\s._-]*(\d{1,2})(?!\d)', re.I)


def detect_chapter_number(filename):
    m = CHAPTER_RE.search(os.path.splitext(filename)[0])
    return int(m.group(1)) if m else 0


def grade_label(g):
    return g.name  # « 3e année » : le nom du niveau seul apparaît dans les noms de fichiers


def _price(raw):
    try:
        return min(max(int(raw), 0), MAX_PRICE_DC)
    except (TypeError, ValueError):
        return 0


def _courses_of(user):
    return list(Content.objects.filter(kind=Content.Kind.COURSE, author=user).exclude(status=Content.Status.ARCHIVED).order_by('title'))


@contributor_required
def start(request):
    subjects = Subject.objects.filter(is_active=True)
    grades = GradeLevel.objects.filter(is_active=True)
    ctx = {'kinds': [(k, v[1]) for k, v in KINDS.items()], 'subjects': subjects, 'grades': grades, 'max_files': MAX_BATCH_FILES,
           'max_price': MAX_PRICE_DC}
    if request.method != 'POST':
        return render(request, 'content/quick_upload.html', ctx)
    kind = request.POST.get('type') if request.POST.get('type') in KINDS else 'cours'
    files = request.FILES.getlist('files')
    errors = []
    if not files:
        errors.append('Choisis au moins un fichier.')
    elif len(files) > MAX_BATCH_FILES:
        errors.append(f'Trop de fichiers d\'un coup (maximum {MAX_BATCH_FILES}). Envoie-les en plusieurs fois.')
        files = []
    _cleanup(request.user)
    batch, kept = uuid.uuid4().hex, 0
    for f in files:
        try:
            validate_upload(f)
        except ValidationError as exc:
            errors.append(f'{f.name} : {exc.messages[0]}')
            continue
        p = PendingFile(user=request.user, batch=batch, name=os.path.basename(f.name)[:255])
        p.file.save(os.path.basename(f.name), f, save=False)
        p.save()
        kept += 1
    if not kept:
        ctx['errors'] = errors
        ctx['selected_kind'] = kind
        return render(request, 'content/quick_upload.html', ctx)
    if errors:
        messages.warning(request, f'{len(errors)} fichier(s) refusé(s) : ' + ' · '.join(errors[:5]))
    qs = f'?type={kind}'
    for key in ('subject', 'grade'):
        if request.POST.get(key, '').isdigit():
            qs += f'&{key}={request.POST[key]}'
    qs += f'&price={_price(request.POST.get("price"))}'
    return redirect(f'/contributeur/depot-rapide/{batch}/{qs}')


def _row(p, kind, subjects, grades, courses, defaults):
    subject = best_match(p.name, subjects) or defaults.get('subject')
    grade = best_match(p.name, grades, grade_label) or defaults.get('grade')
    row = {'p': p, 'title': '' if kind == Content.Kind.PAST_PAPER else clean_title(p.name),
           'subject': subject.pk if subject else '', 'grade': grade.pk if grade else '',
           'year': detect_year(p.name), 'session': detect_session(p.name), 'course': '', 'errors': [], 'skip': False}
    if kind in (Content.Kind.TD, Content.Kind.SUMMARY):
        c = best_match(p.name, courses, lambda x: x.title) or best_match(clean_title(p.name), courses, lambda x: x.title)
        row['course'] = c.pk if c else ''
    row['chapter'] = ''
    n = detect_chapter_number(p.name)
    if n and kind != Content.Kind.PAST_PAPER and row['subject']:
        existing = Chapter.objects.filter(subject_id=row['subject'], grade_level_id=row['grade'] or None, number=n).first()
        row['chapter'] = existing.label if existing else f'Chapitre {n}'
    row['recognized'] = bool(row['subject'])
    return row


@contributor_required
def review(request, batch):
    pending = list(PendingFile.objects.filter(user=request.user, batch=batch))
    if not pending:
        messages.info(request, 'Ce dépôt n\'existe plus (24 h maximum). Recommence.')
        return redirect('content:quick')
    kind_key = request.GET.get('type') or request.POST.get('type') or 'cours'
    kind_key = kind_key if kind_key in KINDS else 'cours'
    kind, kind_label = KINDS[kind_key]
    subjects = list(Subject.objects.filter(is_active=True))
    grades = list(GradeLevel.objects.filter(is_active=True))
    courses = _courses_of(request.user)
    defaults = {'subject': next((s for s in subjects if str(s.pk) == request.GET.get('subject')), None),
                'grade': next((g for g in grades if str(g.pk) == request.GET.get('grade')), None)}
    price = _price(request.POST.get('price', request.GET.get('price', 0)))
    rows = [_row(p, kind, subjects, grades, courses, defaults) for p in pending]

    if request.method == 'POST':
        created = 0
        remaining = []
        for row in rows:
            p, pk = row['p'], row['p'].pk
            row['skip'] = bool(request.POST.get(f'skip_{pk}'))
            for key in ('title', 'subject', 'grade', 'year', 'session', 'course', 'chapter'):
                row[key] = request.POST.get(f'{key}_{pk}', '').strip()
            if row['skip']:
                p.delete_with_file()
                continue
            data = {'title': row['title'], 'subject': row['subject'], 'grade_level': row['grade'], 'description': '', 'body': '',
                    'price_dc': price, 'academic_year': row['year'], 'session': row['session'], 'course': row['course'], 'chapter_name': row['chapter']}
            try:
                with p.file.open('rb') as fh:
                    upload = SimpleUploadedFile(p.name, fh.read())
            except Exception:
                row['errors'] = ['Fichier introuvable : redépose-le.']
                remaining.append(row)
                continue
            form = ContentForm(data, {'file': upload}, kind=kind, author=request.user)
            if form.is_valid():
                with transaction.atomic():
                    form.save()
                    p.delete_with_file()
                created += 1
            else:
                row['errors'] = [f'{form.fields[f].label or f} : {e}' if f in form.fields and f != '__all__' else e
                                 for f, errs in form.errors.items() for e in errs]
                remaining.append(row)
        if not remaining:
            messages.success(request, f'{created} brouillon(s) créé(s). Relis-les puis publie-les (bouton « Publier tous mes brouillons prêts »).')
            return redirect('content:mine')
        if created:
            messages.success(request, f'{created} brouillon(s) créé(s). Corrige les {len(remaining)} fichier(s) ci-dessous.')
        rows = remaining

    return render(request, 'content/quick_review.html', {
        'rows': rows, 'batch': batch, 'type': kind_key, 'kind': kind, 'kind_label': kind_label, 'price': price,
        'subjects': subjects, 'grades': grades, 'courses': courses, 'sessions': Content.Session.choices,
        'is_paper': kind == Content.Kind.PAST_PAPER, 'chapter_options': sorted({c.label for c in Chapter.objects.filter(subject__in=subjects)}), 'has_course': kind in (Content.Kind.TD, Content.Kind.SUMMARY),
        'course_required': kind == Content.Kind.SUMMARY, 'has_price': kind != Content.Kind.PAST_PAPER,
        'unknown': sum(1 for r in rows if not r['recognized']), 'max_price': MAX_PRICE_DC})


@contributor_required
@require_POST
def cancel(request, batch):
    for p in PendingFile.objects.filter(user=request.user, batch=batch):
        p.delete_with_file()
    messages.info(request, 'Dépôt annulé : rien n\'a été créé.')
    return redirect('content:quick')
