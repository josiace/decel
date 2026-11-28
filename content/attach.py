"""Ajouter les PDF après coup : liste « À compléter » (un par un) et dépôt en lot rattaché par nom de fichier."""
import os
import uuid
from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.images import is_image_name, optimize_image
from core.pdfopt import is_pdf_name, optimize_pdf
from imports.engine import norm_name

from .manage import contributor_required
from .models import Content, PendingFile
from .validators import validate_upload

MAX_BATCH_FILES = 40
MAX_PENDING_PER_USER = 120


def incomplete_for(user):
    """Contenus du contributeur qui attendent encore leur fichier ou leur texte."""
    return (Content.objects.filter(author=user, file='', body='').exclude(status=Content.Status.ARCHIVED)
            .select_related('subject', 'grade_level', 'grade_level__track').order_by('subject__name', 'title'))


def attach_file(content, upload):
    """Valide puis enregistre le fichier sur le contenu. Lève ValidationError si le fichier est refusé."""
    validate_upload(upload)
    if is_image_name(upload.name):
        upload = optimize_image(upload)
    elif is_pdf_name(upload.name):
        upload = optimize_pdf(upload)
    content.file.save(os.path.basename(upload.name), upload, save=False)
    content.expected_file = ''
    content.save()


def _stem(name):
    return norm_name(os.path.splitext(os.path.basename(name))[0])


def auto_match(filenames, candidates):
    """{nom de fichier: contenu}. Priorité : nom attendu (colonne fichier du CSV), puis titre identique, puis titre
    contenu dans le nom (ou l'inverse) quand il n'y a qu'un seul candidat. Un contenu n'est rattaché qu'à un fichier."""
    taken, out = set(), {}
    by_expected, by_title = {}, {}
    for c in candidates:
        if c.expected_file:
            by_expected.setdefault(os.path.basename(c.expected_file).casefold(), []).append(c)
        by_title.setdefault(norm_name(c.title), []).append(c)

    def take(c, name):
        if c.pk not in taken:
            taken.add(c.pk)
            out[name] = c
            return True
        return False

    for name in filenames:
        hit = by_expected.get(os.path.basename(name).casefold(), [])
        if len(hit) == 1:
            take(hit[0], name)
    for name in filenames:
        if name in out:
            continue
        hit = [c for c in by_title.get(_stem(name), []) if c.pk not in taken]
        if len(hit) == 1:
            take(hit[0], name)
    for name in filenames:
        if name in out:
            continue
        stem = _stem(name)
        if len(stem) < 6:
            continue
        hit = [c for c in candidates if c.pk not in taken and len(norm_name(c.title)) >= 6
               and (norm_name(c.title) in stem or stem in norm_name(c.title))]
        if len(hit) == 1:
            take(hit[0], name)
    return out


@contributor_required
def todo(request):
    items = list(incomplete_for(request.user))
    return render(request, 'content/todo.html', {'items': items})


@contributor_required
@require_POST
def attach_one(request, pk):
    content = get_object_or_404(Content, pk=pk)
    if not (request.user.is_staff or content.author_id == request.user.pk):
        raise Http404()
    upload = request.FILES.get('file')
    if not upload:
        messages.error(request, 'Choisis un fichier.')
        return redirect('content:todo')
    try:
        attach_file(content, upload)
    except ValidationError as exc:
        messages.error(request, f'« {content.title} » : {exc.messages[0]}')
        return redirect('content:todo')
    messages.success(request, f'Fichier ajouté à « {content.title} ». Il reste en brouillon : ouvre-le pour le publier.')
    return redirect('content:todo')



def _cleanup(user):
    for p in PendingFile.objects.filter(created_at__lt=timezone.now() - timedelta(hours=24)):
        p.delete_with_file()
    for p in PendingFile.objects.filter(user=user).order_by('-created_at')[MAX_PENDING_PER_USER:]:
        p.delete_with_file()


@contributor_required
def bulk(request):
    """Étape 1 : dépôt de plusieurs fichiers (pas de ZIP). Rien n'est rattaché avant ta confirmation."""
    if request.method != 'POST':
        return render(request, 'content/bulk_upload.html', {'waiting': incomplete_for(request.user).count()})
    files = request.FILES.getlist('files')
    if not files:
        return render(request, 'content/bulk_upload.html', {'errors': ['Choisis au moins un fichier.'],
                                                            'waiting': incomplete_for(request.user).count()})
    errors = []
    if len(files) > MAX_BATCH_FILES:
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
        return render(request, 'content/bulk_upload.html', {'errors': errors, 'waiting': incomplete_for(request.user).count()})
    if errors:
        messages.warning(request, f'{len(errors)} fichier(s) refusé(s) : ' + ' · '.join(errors[:5]))
    return redirect('content:bulk_review', batch=batch)


def _review_rows(user, batch):
    pending = list(PendingFile.objects.filter(user=user, batch=batch))
    candidates = list(incomplete_for(user))
    matched = auto_match([p.name for p in pending], candidates)
    return pending, candidates, matched


@contributor_required
def bulk_review(request, batch):
    """Étape 2 : on montre ce que DECEL a reconnu ; tu corriges si besoin puis tu confirmes."""
    pending, candidates, matched = _review_rows(request.user, batch)
    if not pending:
        messages.info(request, 'Ce dépôt n\'existe plus (24 h maximum). Recommence.')
        return redirect('content:bulk')
    if request.method == 'POST':
        chosen, used, done, problems = {}, set(), 0, []
        by_id = {c.pk: c for c in candidates}
        for p in pending:
            raw = request.POST.get(f'assign_{p.pk}', '')
            if raw.isdigit() and int(raw) in by_id:
                if int(raw) in used:
                    problems.append(f'« {by_id[int(raw)].title} » est choisi pour deux fichiers : un seul est possible.')
                    continue
                used.add(int(raw))
                chosen[p.pk] = by_id[int(raw)]
        if problems:
            for m in problems:
                messages.error(request, m)
        else:
            for p in pending:
                content = chosen.get(p.pk)
                if content is None:
                    continue
                with transaction.atomic():
                    content.refresh_from_db()
                    if content.file or content.body:
                        continue  # complété entre-temps : on ne l'écrase pas
                    try:
                        with p.file.open('rb') as fh:
                            from django.core.files.uploadedfile import SimpleUploadedFile
                            attach_file(content, SimpleUploadedFile(p.name, fh.read()))
                        done += 1
                    except ValidationError as exc:
                        messages.error(request, f'{p.name} : {exc.messages[0]}')
            for p in pending:
                p.delete_with_file()
            messages.success(request, f'{done} fichier(s) rattaché(s). Les contenus restent en brouillon : publie-les depuis « Mes contenus ».')
            return redirect('content:todo')
    rows = [{'p': p, 'match': matched.get(p.name)} for p in pending]
    return render(request, 'content/bulk_review.html', {'rows': rows, 'candidates': candidates, 'batch': batch,
                                                        'matched_n': sum(1 for r in rows if r['match'])})


@contributor_required
@require_POST
def bulk_cancel(request, batch):
    for p in PendingFile.objects.filter(user=request.user, batch=batch):
        p.delete_with_file()
    messages.info(request, 'Dépôt annulé : rien n\'a été rattaché.')
    return redirect('content:bulk')
