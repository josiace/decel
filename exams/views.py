import json
import mimetypes

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from catalog.models import Subject
from core.seo import breadcrumbs_ld, seo

from . import services
from .models import Chapter, Attempt, AttemptAnswer, Choice, Exam, Question
from .services import ExamError


def can_view_exam(user, exam):
    if exam.status == Exam.Status.PUBLISHED:
        return True
    return user.is_authenticated and (user.is_staff or exam.author_id == user.pk)


def exam_list(request):
    qs = Exam.objects.filter(status=Exam.Status.PUBLISHED).select_related('subject', 'grade_level')
    q = (request.GET.get('q') or '').strip()[:100]
    subject = request.GET.get('matiere', '')
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
    if subject.isdigit():
        qs = qs.filter(subject_id=int(subject))
    page = Paginator(qs.order_by('-published_at', '-pk'), 12).get_page(request.GET.get('page'))
    if q and not request.GET.get('page'):
        from analytics.services import log_search
        log_search(request, q, 'exam', page.paginator.count)
    params = request.GET.copy()
    params.pop('page', None)
    ctx = {'page': page, 'subjects': Subject.objects.filter(is_active=True), 'q': q,
           'matiere': int(subject) if subject.isdigit() else None, 'querystring': params.urlencode()}
    ctx.update(seo("Examens corrigés pour t'entraîner : questions à choix multiples avec explications.",
                   'Examens — DECEL', noindex=bool(q or subject)))
    return render(request, 'exams/list.html', ctx)


def detail(request, pk, slug):
    exam = get_object_or_404(Exam.objects.select_related('subject', 'author', 'grade_level', 'course'), pk=pk)
    if not can_view_exam(request.user, exam):
        raise Http404()
    if slug != exam.slug:
        return redirect(exam.get_absolute_url(), permanent=True)
    attempts = open_attempt = None
    if request.user.is_authenticated:
        attempts = list(Attempt.objects.filter(user=request.user, exam=exam, status=Attempt.Status.SUBMITTED)[:5])
        open_attempt = Attempt.objects.filter(user=request.user, exam=exam, status=Attempt.Status.IN_PROGRESS).first()
    chapters = list(Chapter.objects.filter(questions__exam=exam).distinct().values_list('name', flat=True)[:12])
    ctx = {'exam': exam, 'attempts': attempts, 'open_attempt': open_attempt, 'question_count': exam.questions.count(), 'chapters': chapters,
           'is_author': request.user.is_authenticated and exam.author_id == request.user.pk}
    topics = (' Au programme : ' + ', '.join(chapters[:5]) + '.') if chapters else ''
    desc = exam.description or f"Examen QCM corrigé de {exam.subject.name} : {ctx['question_count']} questions avec explications."
    crumbs_ld = [('Examens', '/examens/'), (exam.title, None)]
    ctx.update(seo((desc + topics)[:158], f'{exam.title} — examen QCM de {exam.subject.name} — DECEL', og_type='article',
                   noindex=exam.status != Exam.Status.PUBLISHED,
                   structured_data=[breadcrumbs_ld(request, crumbs_ld),
                                    {'@context': 'https://schema.org', '@type': 'Quiz', 'name': exam.title, 'inLanguage': 'fr',
                                     'about': exam.subject.name, 'isAccessibleForFree': True,
                                     'educationalLevel': exam.grade_level.name if exam.grade_level else None,
                                     'teaches': chapters or None,
                                     'dateModified': exam.updated_at.date().isoformat()}]))
    return render(request, 'exams/detail.html', ctx)


@login_required
@require_POST
def start(request, pk):
    exam = get_object_or_404(Exam, pk=pk)
    try:
        attempt, _ = services.start_attempt(request.user, exam)
    except ExamError as exc:
        messages.error(request, str(exc))
        return redirect(exam.get_absolute_url())
    return redirect('exams:take', pk=attempt.pk)


def _own_attempt(request, pk):
    attempt = get_object_or_404(Attempt.objects.select_related('exam', 'exam__course'), pk=pk)
    if attempt.user_id != request.user.pk and not request.user.is_staff:
        raise Http404()
    return attempt


@login_required
def take(request, pk):
    attempt = _own_attempt(request, pk)
    if attempt.user_id != request.user.pk:
        raise Http404()
    if attempt.status == Attempt.Status.SUBMITTED:
        return redirect('exams:result', pk=attempt.pk)
    if services.is_expired(attempt):
        services.submit(attempt)
        messages.info(request, 'Le temps est écoulé : ton examen a été remis automatiquement.')
        return redirect('exams:result', pk=attempt.pk)
    saved = {a.question_id: set(a.selected) for a in attempt.answers.all()}
    questions = list(attempt.exam.questions.prefetch_related('choices'))
    for q in questions:
        q.selected_ids = saved.get(q.pk, set())
        q.choice_rows = list(zip('ABCDEFGHIJ', q.choices.all()))
    deadline = services.deadline(attempt)
    return render(request, 'exams/take.html', {
        'attempt': attempt, 'exam': attempt.exam, 'questions': questions,
        'deadline_iso': deadline.isoformat() if deadline else '', 'answered': sum(1 for q in questions if q.selected_ids)})


@login_required
@require_POST
def autosave(request, pk):
    attempt = _own_attempt(request, pk)
    if attempt.user_id != request.user.pk:
        raise Http404()
    try:
        data = json.loads(request.body or b'{}')
        services.save_answer(attempt, data.get('question'), data.get('choices'))
    except (ValueError, AttributeError):
        return JsonResponse({'ok': False, 'error': 'Requête invalide.'}, status=400)
    except ExamError as exc:
        return JsonResponse({'ok': False, 'error': str(exc)}, status=409)
    return JsonResponse({'ok': True})


@login_required
@require_POST
def submit(request, pk):
    attempt = _own_attempt(request, pk)
    if attempt.user_id != request.user.pk:
        raise Http404()
    if attempt.status == Attempt.Status.IN_PROGRESS:
        # Le formulaire fait foi : on enregistre l'état exact des cases avant de noter.
        for qid in request.POST.getlist('q_present'):
            if not qid.isdigit():
                continue
            ids = [int(v) for v in request.POST.getlist(f'q{qid}') if v.isdigit()]
            try:
                services.save_answer(attempt, int(qid), ids)
            except ExamError:
                pass  # temps écoulé : les réponses déjà sauvegardées comptent
    services.submit(attempt)
    return redirect('exams:result', pk=attempt.pk)


@login_required
def result(request, pk):
    attempt = _own_attempt(request, pk)
    if attempt.status != Attempt.Status.SUBMITTED:
        return redirect('exams:take', pk=attempt.pk)
    questions = list(attempt.exam.questions.prefetch_related('choices'))
    answers = {a.question_id: a for a in attempt.answers.all()}
    rows = []
    for q in questions:
        a = answers.get(q.pk)
        selected, correct = set(a.selected) if a else set(), set(a.correct) if a else {c.pk for c in q.choices.all() if c.is_correct}
        rows.append({'q': q, 'answer': a, 'selected': selected, 'correct': correct, 'score': _fmt(a.score_half if a else 0),
                     'choices': [{'c': c, 'selected': c.pk in selected, 'correct': c.pk in correct} for c in q.choices.all()],
                     'status': 'full' if a and a.is_fully_correct else ('partial' if a and a.score_half else 'wrong')})
    from engagement.views import previous_attempt, share_token
    prev = previous_attempt(attempt)
    progress = {'prev': prev.percent, 'delta': attempt.percent - prev.percent} if prev else None
    token = share_token(attempt)
    share_url = request.build_absolute_uri(f'/partage/{token}/')
    share_text = (f'J\'ai eu {attempt.percent} % au QCM « {attempt.exam.title} » sur DECEL'
                  + (f' (+{progress["delta"]} points)' if progress and progress['delta'] > 0 else '') + f' : {share_url}')
    return render(request, 'exams/result.html', {
        'progress': progress, 'share_url': share_url, 'share_text': share_text,
        'attempt': attempt, 'exam': attempt.exam, 'rows': rows, 'score': _fmt(attempt.score_half), 'maximum': _fmt(attempt.max_half)})


def _fmt(half):
    return f'{half // 2}' if half % 2 == 0 else f'{half // 2},5'


@login_required
def my_errors(request):
    seen, rows = set(), []
    qs = (AttemptAnswer.objects.filter(attempt__user=request.user, attempt__status=Attempt.Status.SUBMITTED)
          .select_related('question', 'question__exam', 'attempt').prefetch_related('question__choices')
          .order_by('-attempt__submitted_at', '-pk'))
    latest = {}
    for a in qs:
        latest.setdefault(a.question_id, a)  # la réponse la plus récente à chaque question
    for a in latest.values():
        if a.is_fully_correct or a.question.exam.status == Exam.Status.DRAFT:
            continue
        q, selected, correct = a.question, set(a.selected), set(a.correct)
        rows.append({'q': q, 'answer': a, 'choices': [{'c': c, 'selected': c.pk in selected, 'correct': c.pk in correct}
                                                      for c in q.choices.all()]})
    rows.sort(key=lambda r: r['answer'].attempt.submitted_at, reverse=True)
    page = Paginator(rows, 10).get_page(request.GET.get('page'))
    return render(request, 'exams/errors.html', {'page': page, 'total': len(rows)})


@login_required
def question_image(request, pk):
    """Les photos de questions sont privées : visibles seulement si l'examen est accessible."""
    q = get_object_or_404(Question.objects.select_related('exam'), pk=pk)
    if not q.image or not can_view_exam(request.user, q.exam):
        raise Http404()
    ctype = mimetypes.guess_type(q.image.name)[0] or 'application/octet-stream'
    if not ctype.startswith('image/'):
        raise Http404()
    resp = FileResponse(q.image.open('rb'), content_type=ctype)
    resp['X-Content-Type-Options'] = 'nosniff'
    resp['Cache-Control'] = 'private, max-age=3600'
    resp['Content-Security-Policy'] = "default-src 'none'; sandbox"
    return resp
