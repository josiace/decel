"""Espace contributeur : créer, modifier, publier ses examens et leurs questions."""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from django.http import HttpResponse

from core import moderation

from . import csv_import, services
from .forms import ExamForm, QuestionForm
from content.manage import chapter_options
from .models import Chapter, Exam, Question
from .services import ExamError


def contributor_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.can_create_exams:
            messages.error(request, "Cette page est réservée aux contributeurs autorisés.")
            return redirect('accounts:accueil')
        return view(request, *args, **kwargs)
    return wrapper


def _own_or_404(user, pk):
    exam = get_object_or_404(Exam, pk=pk)
    if not (user.is_staff or exam.author_id == user.pk):
        raise Http404()
    return exam


@contributor_required
def mine(request):
    exams = Exam.objects.filter(author=request.user).select_related('subject').annotate(
        nq=Count('questions', distinct=True), na=Count('attempts', distinct=True)).order_by('-updated_at')
    return render(request, 'exams/manage_list.html', {'exams': exams, 'drafts': sum(1 for e in exams if e.status == Exam.Status.DRAFT)})


@contributor_required
def create(request):
    form = ExamForm(request.POST or None, author=request.user)
    if request.method == 'POST' and form.is_valid():
        exam = form.save()
        messages.success(request, 'Examen créé en brouillon. Ajoute maintenant tes questions.')
        return redirect('exams:edit', pk=exam.pk)
    return render(request, 'exams/manage_exam_form.html', {'form': form, 'is_new': True,
                                                           'chapter_options': chapter_options(form['subject'].value(), form['grade_level'].value())})


@contributor_required
def edit(request, pk):
    exam = _own_or_404(request.user, pk)
    form = ExamForm(request.POST or None, instance=exam)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Modifications enregistrées.')
        return redirect('exams:edit', pk=exam.pk)
    return render(request, 'exams/manage_exam_form.html', {
        'form': form, 'exam': exam, 'is_new': False, 'questions': exam.questions.prefetch_related('choices'),
        'problems': services.validate_exam(exam), 'attempts': exam.attempts.count(),
        'chapter_options': chapter_options(exam.subject_id, exam.grade_level_id)})


@contributor_required
@require_POST
def publish_all(request):
    from content.manage import _report
    res = moderation.publish_all_for(request.user, contents=[], exams=Exam.objects.filter(author=request.user, status=Exam.Status.DRAFT))
    _report(request, res)
    return redirect('exams:mine')


@contributor_required
@require_POST
def action(request, pk):
    exam = _own_or_404(request.user, pk)
    what = request.POST.get('action')
    try:
        if what == 'publish':
            try:
                result = moderation.request_publication(exam, request.user)
            except moderation.ModerationError as exc:
                raise ExamError(str(exc))
            messages.success(request, 'Examen publié.' if result == 'published'
                             else "Envoyé à l'équipe pour validation. Il sera visible dès qu'il est validé.")
        elif what == 'withdraw':
            try:
                moderation.withdraw(exam)
            except moderation.ModerationError as exc:
                raise ExamError(str(exc))
            messages.success(request, 'Retiré de la file de validation : il est redevenu un brouillon.')
        elif what == 'archive':
            services.archive(exam)
            messages.success(request, 'Examen retiré du catalogue. Les résultats existants sont conservés.')
        elif what == 'regrade':
            n = services.regrade_exam(exam)
            messages.success(request, f'{n} tentative{"s" if n > 1 else ""} recalculée{"s" if n > 1 else ""}.')
        elif what == 'delete':
            if exam.attempts.exists() or exam.status == Exam.Status.PUBLISHED:
                raise ExamError("Impossible de supprimer un examen publié ou déjà passé : archive-le.")
            exam.delete()
            messages.success(request, 'Brouillon supprimé.')
            return redirect('exams:mine')
        else:
            raise ExamError('Action inconnue.')
    except ExamError as exc:
        messages.error(request, str(exc))
    return redirect('exams:edit', pk=exam.pk)


@contributor_required
def question_edit(request, pk, qpk=None):
    exam = _own_or_404(request.user, pk)
    question = get_object_or_404(Question, pk=qpk, exam=exam) if qpk else None
    form = QuestionForm(request.POST or None, request.FILES or None, instance=question, exam=exam)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Question enregistrée.')
        if request.POST.get('then') == 'another':
            return redirect('exams:question_new', pk=exam.pk)
        return redirect('exams:edit', pk=exam.pk)
    return render(request, 'exams/manage_question_form.html', {'form': form, 'exam': exam, 'question': question,
                                                              'chapters': Chapter.objects.filter(subject=exam.subject)})


@contributor_required
@require_POST
def question_delete(request, pk, qpk):
    exam = _own_or_404(request.user, pk)
    question = get_object_or_404(Question, pk=qpk, exam=exam)
    if exam.attempts.exists():
        messages.error(request, "Cet examen a déjà été passé : modifie la question au lieu de la supprimer.")
        return redirect('exams:edit', pk=exam.pk)
    if question.image:
        question.image.delete(save=False)
    question.delete()
    for i, q in enumerate(exam.questions.all()):
        if q.position != i:
            Question.objects.filter(pk=q.pk).update(position=i)
    messages.success(request, 'Question supprimée.')
    return redirect('exams:edit', pk=exam.pk)


@contributor_required
def import_csv(request, pk):
    exam = _own_or_404(request.user, pk)
    if exam.status == Exam.Status.PUBLISHED:
        messages.error(request, "Retire d'abord l'examen du catalogue pour importer des questions en toute sécurité.")
        return redirect('exams:edit', pk=exam.pk)
    errors, rows = [], []
    if request.method == 'POST':
        upload = request.FILES.get('file')
        if not upload:
            errors = ['Choisis un fichier CSV.']
        elif not upload.name.lower().endswith(('.csv', '.txt')):
            errors = ['Envoie un fichier .csv.']
        else:
            rows, errors = csv_import.parse(upload)
            if not errors:
                n = csv_import.import_rows(exam, rows)
                messages.success(request, f'{n} question{"s" if n > 1 else ""} importée{"s" if n > 1 else ""}. Relis-les puis publie.')
                return redirect('exams:edit', pk=exam.pk)
    return render(request, 'exams/manage_import.html', {'exam': exam, 'errors': errors[:50], 'more_errors': max(0, len(errors) - 50)})


@contributor_required
def csv_template(request):
    resp = HttpResponse('\ufeff' + csv_import.TEMPLATE, content_type='text/csv; charset=utf-8')
    resp['Content-Disposition'] = 'attachment; filename="modele-questions.csv"'
    return resp
