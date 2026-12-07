"""API mobile de DECEL 2 : JSON pur, aucune dépendance, réutilise les services existants.

Authentification :
- Lecture (GET) : session web (PWA) ou en-tête `Authorization: Token <jeton>`.
- Écriture (POST) : jeton uniquement (jamais le cookie de session), donc aucune
  surface CSRF : les vues sont exemptées de CSRF et refusent la session.
Le jeton est délivré par /api/auth/connexion/ ; seule son empreinte SHA-256 est stockée.
"""
import json

from django.contrib.auth import authenticate
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from catalog.models import Country, GradeLevel, Subject
from content.models import Content
from content.services import can_access
from engagement.badges import BY_CODE
from engagement.services import effective_streak, leaderboard, level_progress
from exams import services as exam_services
from exams.models import Attempt, Exam
from exams.services import ExamError
from wallet.services import get_balance

from .models import ApiToken

PAGE_SIZE = 20
MAX_PAGE_SIZE = 50
TRANSACTIONS_LIMIT = 20


# ------------------------------------------------------------------ aides

def _json_body(request):
    try:
        data = json.loads(request.body or b'{}')
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _token_raw(request):
    header = request.headers.get('Authorization', '')
    return header[6:].strip() if header.startswith('Token ') else ''


def _resolve_user(request, token_only=False):
    """Utilisateur de la requête : jeton d'abord, session ensuite (lecture seule)."""
    user = ApiToken.authenticate(_token_raw(request))
    if user is not None:
        return user
    if not token_only and request.user.is_authenticated:
        return request.user
    return None


def _unauthorized():
    return JsonResponse({'erreur': 'Authentification requise.'}, status=401)


def _bad_request(message):
    return JsonResponse({'erreur': message}, status=400)


def _page_params(request):
    try:
        page_size = min(max(int(request.GET.get('page_size', PAGE_SIZE)), 1), MAX_PAGE_SIZE)
    except ValueError:
        page_size = PAGE_SIZE
    return page_size, request.GET.get('page')


def _published_content_qs():
    return (Content.objects.filter(status=Content.Status.PUBLISHED)
            .select_related('subject', 'country', 'grade_level'))


def _published_exam_qs():
    return (Exam.objects.filter(status=Exam.Status.PUBLISHED)
            .select_related('subject', 'grade_level'))


def _question_payload(question):
    return {
        'id': question.pk,
        'texte': question.text,
        'photo': (reverse('exams:image', args=[question.pk]) if question.image else None),
        'propositions': [
            {'id': choice.pk, 'texte': choice.text}
            for choice in question.choices.all()
        ],
    }


def _exam_paper(exam):
    return [
        _question_payload(question)
        for question in exam.questions.prefetch_related('choices')
    ]


def _content_brief(content):
    return {
        'id': content.pk,
        'titre': content.title,
        'type': content.kind,
        'matiere': content.subject.name,
        'pays': content.country.name if content.country else None,
        'classe': content.grade_level.name if content.grade_level else None,
        'prix_dc': content.price_dc,
        'gratuit': content.price_dc == 0,
        'resume': content.description,
    }


def _content_detail(request, content):
    data = _content_brief(content)
    data.update({
        'texte': content.body,
        'fichier': (request.build_absolute_uri(reverse('content:file', args=[content.pk]))
                    if content.file else None),
        'video_youtube': content.youtube_id or None,
    })
    return data


def _exam_brief(exam):
    return {
        'id': exam.pk,
        'titre': exam.title,
        'matiere': exam.subject.name,
        'classe': exam.grade_level.name if exam.grade_level else None,
        'duree_minutes': exam.duration_minutes or None,
        'nb_questions': exam.questions.count(),
        'seuil_reussite': exam.passing_percent,
    }


def _attempt_result(attempt):
    return {
        'tentative_id': attempt.pk,
        'score': attempt.score_half / 2,
        'maximum': attempt.max_half / 2,
        'pourcentage': attempt.percent,
        'reussi': attempt.passed,
    }


def _user_payload(user):
    stats = getattr(user, 'progress', None)
    xp = stats.xp if stats else 0
    niveau, xp_niveau, xp_requis, pourcentage = level_progress(xp)
    return {
        'id': user.pk,
        'email': user.email,
        'prenom': user.first_name,
        'nom': user.last_name,
        'is_staff': user.is_staff,
        'progression': {
            'xp': xp,
            'niveau': niveau,
            'xp_niveau': xp_niveau,
            'xp_requis': xp_requis,
            'pourcentage': pourcentage,
            'serie_jours': effective_streak(stats) if stats else 0,
        },
        'solde_dc': get_balance(user),
    }


# ------------------------------------------------------------------ authentification

@csrf_exempt
@require_POST
def auth_connexion(request):
    """Connexion par e-mail et mot de passe. Renvoie un jeton que l'app conserve."""
    data = _json_body(request)
    if data is None:
        return _bad_request('Corps JSON attendu.')
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''
    if not email or not password:
        return _bad_request('E-mail et mot de passe requis.')
    user = authenticate(request, username=email, password=password)
    if user is None:
        return JsonResponse({'erreur': 'E-mail ou mot de passe incorrect.'}, status=401)
    _, raw = ApiToken.issue(user)
    return JsonResponse({'jeton': raw, 'utilisateur': _user_payload(user)})


@csrf_exempt
@require_POST
def auth_deconnexion(request):
    """Révoque le jeton utilisé pour cette requête (déconnexion d'un appareil)."""
    raw = _token_raw(request)
    if not raw:
        return _unauthorized()
    token = ApiToken.objects.filter(token_hash=ApiToken._hash(raw)).first()
    if token is None:
        return _unauthorized()
    token.delete()
    return JsonResponse({'ok': True})


@require_GET
def auth_me(request):
    user = _resolve_user(request)
    if user is None:
        return _unauthorized()
    return JsonResponse({'utilisateur': _user_payload(user)})


# ------------------------------------------------------------------ catalogue et contenus

@require_GET
def catalogue(request):
    return JsonResponse({
        'matieres': [
            {'id': s.pk, 'nom': s.name, 'icone': s.icon,
             'nb_contenus': s.contents.filter(status=Content.Status.PUBLISHED).count()}
            for s in Subject.objects.filter(is_active=True)
        ],
        'pays': [{'id': c.pk, 'nom': c.name} for c in Country.objects.filter(is_active=True)],
        'niveaux': [{'id': n.pk, 'nom': n.name} for n in GradeLevel.objects.filter(is_active=True)],
    })


@require_GET
def contenus_list(request):
    qs = _published_content_qs()
    q = (request.GET.get('q') or '').strip()[:100]
    if q:
        qs = qs.filter(title__icontains=q)
    matiere = request.GET.get('matiere', '')
    if matiere.isdigit():
        qs = qs.filter(subject_id=int(matiere))
    kind = request.GET.get('type', '')
    if kind in Content.Kind.values:
        qs = qs.filter(kind=kind)
    if request.GET.get('gratuit') == '1':
        qs = qs.filter(price_dc=0)
    page_size, page_number = _page_params(request)
    page = Paginator(qs.order_by('-published_at', '-pk'), page_size).get_page(page_number)
    return JsonResponse({
        'total': page.paginator.count,
        'pages': page.paginator.num_pages,
        'page': page.number,
        'resultats': [_content_brief(content) for content in page.object_list],
    })


@require_GET
def contenu_detail(request, pk):
    user = _resolve_user(request)
    if user is None:
        return _unauthorized()
    content = _published_content_qs().filter(pk=pk).first()
    if content is None:
        return JsonResponse({'erreur': 'Contenu introuvable.'}, status=404)
    if not can_access(user, content):
        return JsonResponse({'erreur': 'Achat requis pour ce contenu.'}, status=403)
    return JsonResponse({'contenu': _content_detail(request, content)})


# ------------------------------------------------------------------ examens

@require_GET
def examens_list(request):
    qs = _published_exam_qs()
    q = (request.GET.get('q') or '').strip()[:100]
    if q:
        qs = qs.filter(title__icontains=q)
    matiere = request.GET.get('matiere', '')
    if matiere.isdigit():
        qs = qs.filter(subject_id=int(matiere))
    page_size, page_number = _page_params(request)
    page = Paginator(qs.order_by('-published_at', '-pk'), page_size).get_page(page_number)
    return JsonResponse({
        'total': page.paginator.count,
        'pages': page.paginator.num_pages,
        'page': page.number,
        'resultats': [_exam_brief(exam) for exam in page.object_list],
    })


@require_GET
def examen_detail(request, pk):
    exam = _published_exam_qs().filter(pk=pk).first()
    if exam is None:
        return JsonResponse({'erreur': 'Examen introuvable.'}, status=404)
    data = _exam_brief(exam)
    data['questions'] = _exam_paper(exam)
    return JsonResponse({'examen': data})


@csrf_exempt
@require_POST
def examen_demarrer(request, pk):
    """Démarre (ou reprend) la tentative. Les bonnes réponses ne partent jamais."""
    user = _resolve_user(request, token_only=True)
    if user is None:
        return _unauthorized()
    exam = _published_exam_qs().filter(pk=pk).first()
    if exam is None:
        return JsonResponse({'erreur': 'Examen introuvable.'}, status=404)
    try:
        attempt, created = exam_services.start_attempt(user, exam)
    except ExamError as exc:
        return JsonResponse({'erreur': str(exc)}, status=409)
    deadline = exam_services.deadline(attempt)
    return JsonResponse({
        'tentative_id': attempt.pk,
        'deja_commencee': not created,
        'expire_le': deadline.isoformat() if deadline else None,
        'questions': _exam_paper(attempt.exam),
    })


@csrf_exempt
@require_POST
def examen_reponses(request, pk):
    """Sauvegarde automatique d'une réponse (même contrat que l'autosave web)."""
    user = _resolve_user(request, token_only=True)
    if user is None:
        return _unauthorized()
    attempt = Attempt.objects.filter(user=user, exam_id=pk,
                                     status=Attempt.Status.IN_PROGRESS).first()
    if attempt is None:
        return JsonResponse({'erreur': 'Aucune tentative en cours pour cet examen.'}, status=409)
    data = _json_body(request)
    if data is None:
        return _bad_request('Corps JSON attendu.')
    try:
        exam_services.save_answer(attempt, data.get('question'), data.get('choices'))
    except ExamError as exc:
        return JsonResponse({'erreur': str(exc)}, status=409)
    except (TypeError, ValueError):
        return _bad_request('Réponse invalide.')
    return JsonResponse({'ok': True})


@csrf_exempt
@require_POST
def examen_remettre(request, pk):
    """Remet la tentative et renvoie la note. Rejouable sans risque (idempotent)."""
    user = _resolve_user(request, token_only=True)
    if user is None:
        return _unauthorized()
    attempt = Attempt.objects.filter(user=user, exam_id=pk,
                                     status=Attempt.Status.IN_PROGRESS).first()
    if attempt is None:
        already = Attempt.objects.filter(user=user, exam_id=pk,
                                         status=Attempt.Status.SUBMITTED).first()
        if already:
            return JsonResponse({'resultat': _attempt_result(already), 'deja_remise': True})
        return JsonResponse({'erreur': 'Aucune tentative en cours pour cet examen.'}, status=409)
    try:
        exam_services.submit(attempt)
    except ExamError as exc:
        return JsonResponse({'erreur': str(exc)}, status=409)
    attempt.refresh_from_db()
    return JsonResponse({'resultat': _attempt_result(attempt), 'deja_remise': False})


# ------------------------------------------------------------------ progression, classement, portefeuille

@require_GET
def progres(request):
    user = _resolve_user(request)
    if user is None:
        return _unauthorized()
    data = _user_payload(user)
    data['badges'] = [
        {
            'code': badge.code,
            'nom': BY_CODE[badge.code][1] if badge.code in BY_CODE else badge.code,
            'icone': BY_CODE[badge.code][3] if badge.code in BY_CODE else '',
            'obtenu_le': badge.awarded_at.isoformat(),
        }
        for badge in user.badges.order_by('-awarded_at')
    ]
    return JsonResponse({'utilisateur': data})


@require_GET
def classement(request):
    period = request.GET.get('periode', 'week')
    if period not in ('week', 'total'):
        period = 'week'
    user = _resolve_user(request)
    lines, mine = leaderboard(period=period, me=user)
    return JsonResponse({
        'periode': period,
        'lignes': [{'rang': rank, 'nom': name, 'xp': xp, 'moi': is_me}
                   for rank, name, xp, is_me in lines],
        'mon_rang': mine[0] if mine else None,
        'mon_xp': mine[1] if mine else None,
    })


@require_GET
def portefeuille(request):
    user = _resolve_user(request)
    if user is None:
        return _unauthorized()
    wallet = getattr(user, 'wallet', None)
    transactions = [
        {
            'montant': tx.amount,
            'type': tx.kind,
            'description': tx.description,
            'solde_apres': tx.balance_after,
            'cree_le': tx.created_at.isoformat(),
        }
        for tx in wallet.transactions.order_by('-created_at', '-pk')[:TRANSACTIONS_LIMIT]
    ] if wallet else []
    return JsonResponse({
        'solde_dc': wallet.balance if wallet else 0,
        'transactions': transactions,
    })
