from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from catalog.models import Country, GradeLevel, Subject, Track

from . import engine
from .models import ImportJob
from .samples import AI_PROMPT, TEMPLATE_CSV


def _publish_sentence(user, stats):
    parts = []
    if stats.get('published'):
        parts.append(f"{stats['published']} publié(s)")
    if stats.get('pending'):
        parts.append(f"{stats['pending']} envoyé(s) à l'équipe pour validation")
    if stats.get('not_published'):
        parts.append(f"{len(stats['not_published'])} laissé(s) en brouillon (fichier ou question manquants)")
    return ' · '.join(parts) + '.' if parts else 'Rien à publier.'


def _allowed(user):
    return user.can_create_courses or user.can_create_exams


def _guard(view):
    @login_required
    def wrapper(request, *args, **kwargs):
        if not _allowed(request.user):
            messages.error(request, "Cette page est réservée aux contributeurs autorisés.")
            return redirect('accounts:accueil')
        return view(request, *args, **kwargs)
    wrapper.__name__ = view.__name__
    return wrapper


def _cleanup(user):
    for job in ImportJob.objects.filter(created_at__lt=timezone.now() - timedelta(hours=24)):
        job.delete_files()
        job.delete()
    for job in ImportJob.objects.filter(user=user)[5:]:  # jamais plus de 5 envois en attente par personne
        job.delete_files()
        job.delete()


def _form_context(extra=None):
    ctx = {'subjects': Subject.objects.filter(is_active=True), 'countries': Country.objects.filter(is_active=True),
           'grades': GradeLevel.objects.filter(is_active=True).select_related('track'),
           'tracks': Track.objects.filter(is_active=True), 'ai_prompt': AI_PROMPT}
    ctx.update(extra or {})
    return ctx


@_guard
def upload(request):
    """Étape 1 : envoi du CSV (+ ZIP facultatif) et vérification complète, sans rien écrire."""
    if request.method != 'POST':
        return render(request, 'imports/upload.html', _form_context())
    csv_files, zip_file = request.FILES.getlist('csv'), request.FILES.get('zip')
    errors = []
    if not csv_files:
        errors.append('Choisis au moins un fichier .csv.')
    errors += [f'« {f.name} » : ce n\'est pas un fichier .csv.' for f in csv_files if not f.name.lower().endswith(('.csv', '.txt'))]
    if zip_file and not zip_file.name.lower().endswith('.zip'):
        errors.append('Le second fichier doit être un .zip.')
    defaults = {k: request.POST.get(k, '').strip() for k in ('matiere', 'pays', 'filiere', 'niveau')}
    allow = request.POST.get('allow_duplicates') == 'on'
    publish_after = request.POST.get('publish_after') == 'on'
    if not errors:
        _cleanup(request.user)
        files = [(f.name, f.read(engine.MAX_CSV_BYTES + 1)) for f in csv_files]
        multi = len(files) > 1
        csv_input = files if multi else files[0][1]
        stored = engine.pack_csvs(files) if multi else files[0][1]
        zip_bytes = zip_file.read() if zip_file else b''
        try:
            plan = engine.build_plan(request.user, csv_input, zip_bytes, defaults, allow)
            engine.check_files(plan)
        except engine.ImportErrors as exc:
            errors = exc.errors
        else:
            job = ImportJob(user=request.user, defaults=defaults, allow_duplicates=allow, multi=multi, publish_after=publish_after)
            job.csv_file.save('import.zip' if multi else 'import.csv', ContentFile(stored), save=False)
            if zip_bytes:
                job.zip_file.save('import.zip', ContentFile(zip_bytes), save=False)
            job.save()
            return render(request, 'imports/preview.html', {'plan': plan, 'job': job, 'stats': plan['stats']})
    return render(request, 'imports/upload.html', _form_context({
        'errors': errors[:60], 'more_errors': max(0, len(errors) - 60), 'values': defaults, 'allow': allow}))


@_guard
@require_POST
def confirm(request, pk):
    """Étape 2 : on relit les fichiers conservés (l'état de la base peut avoir changé) puis on écrit."""
    job = get_object_or_404(ImportJob, pk=pk, user=request.user)
    if job.created_at < timezone.now() - timedelta(hours=24):
        job.delete_files()
        job.delete()
        raise Http404()
    with job.csv_file.open('rb') as f:
        csv_bytes = f.read()
    zip_bytes = b''
    if job.zip_file:
        with job.zip_file.open('rb') as f:
            zip_bytes = f.read()
    try:
        csv_input = engine.unpack_csvs(csv_bytes) if job.multi else csv_bytes
        plan = engine.build_plan(request.user, csv_input, zip_bytes, job.defaults, job.allow_duplicates)
        engine.check_files(plan)
        stats = engine.apply_plan(request.user, plan, publish_after=job.publish_after)
    except engine.ImportErrors as exc:
        return render(request, 'imports/upload.html', _form_context({'errors': exc.errors[:60], 'values': job.defaults}))
    job.delete_files()
    job.delete()
    messages.success(request, f"Import terminé : {stats['exams']} examen(s), {stats['questions']} question(s), "
                              f"{stats['courses']} cours, {stats.get('summaries', 0)} résumé(s), {stats['tds']} TD, {stats['corrections']} corrigé(s). "
                              + (_publish_sentence(request.user, stats) if job.publish_after else "Tout est en brouillon."))
    if stats.get('waiting') or stats.get('empty'):
        messages.info(request, 'Certains contenus attendent leur PDF : ajoute-les ici, un par un ou en lot.')
        return redirect('content:todo')
    return redirect('accounts:accueil')


@_guard
@require_POST
def cancel(request, pk):
    job = get_object_or_404(ImportJob, pk=pk, user=request.user)
    job.delete_files()
    job.delete()
    messages.info(request, 'Import annulé : rien n\'a été créé.')
    return redirect('imports:upload')


@_guard
def template(request):
    resp = HttpResponse('﻿' + TEMPLATE_CSV, content_type='text/csv; charset=utf-8')
    resp['Content-Disposition'] = 'attachment; filename="modele-import.csv"'
    return resp
