"""API hors ligne : télécharger un paquet de révision, reprendre une tentative,
rejouer les actions faites sans connexion.

Principe : tout est rejoué par les services existants, qui sont déjà idempotents
(sauvegarde de réponse `update_or_create`, remise rejouable sans risque,
complétion de contenu `get_or_create`). Une synchronisation répétée ne paie
pas deux fois d'XP ni de DC.
"""
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from content.models import Content
from content.services import ContentError, can_access, mark_completed
from exams import services as exam_services
from exams.models import Attempt, Exam
from exams.services import ExamError

from .views import (_bad_request, _exam_paper, _json_body, _published_content_qs,
                    _published_exam_qs, _resolve_user, _unauthorized, _attempt_result,
                    _exam_brief, _content_brief, _content_detail)

MAX_ITEMS = 50
MAX_TENTATIVES = 20
SAVED_ANSWERS_LIMIT = 200


def _can_access_content(user, content):
    try:
        return can_access(user, content)
    except Exception:
        return False


@require_GET
def hors_ligne_etat(request):
    """État côté serveur pour reprendre proprement après une coupure :
    tentatives en cours (avec les réponses déjà sauvegardées) et contenus terminés."""
    user = _resolve_user(request)
    if user is None:
        return _unauthorized()
    tentatives = []
    for attempt in (Attempt.objects.filter(user=user, status=Attempt.Status.IN_PROGRESS)
                    .select_related('exam')):
        deadline = exam_services.deadline(attempt)
        answers = {}
        for answer in attempt.answers.all():
            answers[str(answer.question_id)] = answer.selected
        tentatives.append({
            'tentative_id': attempt.pk,
            'examen_id': attempt.exam_id,
            'expire_le': deadline.isoformat() if deadline else None,
            'reponses': answers,
        })
    return JsonResponse({
        'tentatives': tentatives,
        'contenus_termines': list(
            user.completions.order_by('-completed_at').values_list('content_id', flat=True)[:SAVED_ANSWERS_LIMIT]
        ),
    })


@require_GET
def hors_ligne_paquet(request):
    """Paquet de révision à mettre en cache : contenus accessibles (texte et
    fichier inclus) et sujets d'examens (sans les bonnes réponses)."""
    user = _resolve_user(request)
    if user is None:
        return _unauthorized()
    try:
        limit = min(max(int(request.GET.get('limite', 20)), 1), MAX_ITEMS)
    except ValueError:
        limit = 20
    matiere = request.GET.get('matiere', '')
    contents = _published_content_qs()
    exams = _published_exam_qs()
    if matiere.isdigit():
        contents = contents.filter(subject_id=int(matiere))
        exams = exams.filter(subject_id=int(matiere))
    contenus = []
    for content in contents.order_by('-published_at', '-pk')[:limit]:
        item = _content_brief(content)
        if _can_access_content(user, content):
            item.update(_content_detail(request, content))
            item['acces'] = True
        else:
            item['acces'] = False
        contenus.append(item)
    return JsonResponse({
        'contenus': contenus,
        'examens': [dict(_exam_brief(exam), questions=_exam_paper(exam))
                    for exam in exams.order_by('-published_at', '-pk')[:limit]],
    })


def _sync_tentative(user, item):
    """Rejoue une tentative faite hors ligne. Renvoie (payload, http_status)."""
    if not isinstance(item, dict):
        return {'examen': None, 'ok': False, 'erreur': 'Format attendu : {"examen": id, "reponses": [...]}.'}, 400
    exam = _published_exam_qs().filter(pk=item.get('examen')).first()
    if exam is None:
        return {'examen': item.get('examen'), 'ok': False, 'erreur': 'Examen introuvable.'}, 404
    submitted = Attempt.objects.filter(user=user, exam=exam, status=Attempt.Status.SUBMITTED).first()
    if submitted:
        return {'examen': exam.pk, 'ok': True, 'deja_remise': True,
                'resultat': _attempt_result(submitted), 'erreurs_reponses': []}, 200
    try:
        attempt, _created = exam_services.start_attempt(user, exam)
    except ExamError as exc:
        return {'examen': exam.pk, 'ok': False, 'erreur': str(exc)}, 409
    erreurs = []
    reponses = item.get('reponses')
    if isinstance(reponses, list):
        for answer in reponses[:MAX_ITEMS]:
            if not isinstance(answer, dict):
                erreurs.append('Format de réponse invalide.')
                continue
            try:
                exam_services.save_answer(attempt, answer.get('question'), answer.get('choices'))
            except (ExamError, TypeError, ValueError) as exc:
                erreurs.append(str(exc) if isinstance(exc, ExamError) else 'Réponse invalide.')
    resultat = None
    if item.get('remettre'):
        attempt.refresh_from_db()
        try:
            exam_services.submit(attempt)
            attempt.refresh_from_db()
            resultat = _attempt_result(attempt)
        except ExamError as exc:
            return {'examen': exam.pk, 'ok': False, 'erreur': str(exc),
                    'erreurs_reponses': erreurs}, 409
    return {'examen': exam.pk, 'ok': True, 'deja_remise': False,
            'resultat': resultat, 'erreurs_reponses': erreurs}, 200


def _sync_contenu(user, content_id):
    content = _published_content_qs().filter(pk=content_id).first()
    if content is None:
        return {'id': content_id, 'ok': False, 'erreur': 'Contenu introuvable.'}
    try:
        created = mark_completed(user, content)
    except ContentError as exc:
        return {'id': content_id, 'ok': False, 'erreur': str(exc)}
    return {'id': content_id, 'ok': True, 'nouveau': created}


@csrf_exempt
@require_POST
def hors_ligne_synchroniser(request):
    """Rejoue les actions accumulées hors ligne : réponses et remises d'examens,
    contenus terminés. Toutes les entrées sont traitées ; chaque entrée renvoie
    son propre statut (idempotent : rejouer ne paie pas deux fois)."""
    user = _resolve_user(request, token_only=True)
    if user is None:
        return _unauthorized()
    data = _json_body(request)
    if data is None:
        return _bad_request('Corps JSON attendu.')
    tentatives_in = data.get('tentatives')
    if tentatives_in is None:
        tentatives_in = []
    if not isinstance(tentatives_in, list) or not isinstance(data.get('contenus_termines', []), list):
        return _bad_request('Format attendu : {"tentatives": [...], "contenus_termines": [...]}.')
    tentatives = []
    for item in tentatives_in[:MAX_TENTATIVES]:
        payload, status = _sync_tentative(user, item)
        payload['http'] = status
        tentatives.append(payload)
    contenus = [_sync_contenu(user, content_id)
                for content_id in (data.get('contenus_termines') or [])[:MAX_ITEMS]]
    return JsonResponse({'tentatives': tentatives, 'contenus_termines': contenus})
