"""Validation des publications.

Règle : l'équipe et les contributeurs « de confiance » publient directement ; pour les autres, « Publier » envoie le
contenu en attente de validation (statut « pending »). L'équipe valide un par un ou par lot depuis l'administration.
"""


class ModerationError(Exception):
    pass


def _kind(obj):
    from exams.models import Exam
    return 'exam' if isinstance(obj, Exam) else 'content'


def _services(obj):
    if _kind(obj) == 'exam':
        from exams import services
        return services, services.ExamError
    from content import services
    return services, services.ContentError


def check_ready(obj):
    """Lève ModerationError si l'élément n'est pas publiable (fichier/texte manquant, examen incomplet...)."""
    if _kind(obj) == 'exam':
        from exams.services import validate_exam
        problems = validate_exam(obj)
        if problems:
            raise ModerationError(' '.join(problems[:3]))
    elif not obj.title.strip() or not obj.has_material:
        raise ModerationError('Ajoute un fichier, un texte ou un lien YouTube avant de publier.')
    elif obj.kind == 'past_paper' and not (obj.academic_year and obj.session):
        raise ModerationError("Indique l'année universitaire et la session de l'ancien sujet.")


def request_publication(obj, user):
    """Publie directement (de confiance) ou met en attente. Retourne 'published' ou 'pending'."""
    check_ready(obj)
    services, _ = _services(obj)
    if user.publishes_directly:
        services.publish(obj)
        obj.review_note = ''
        obj.save(update_fields=['review_note'])
        return 'published'
    obj.status = obj.Status.PENDING
    obj.review_note = ''
    obj.save(update_fields=['status', 'review_note', 'updated_at'])
    return 'pending'


def _notify(obj, text):
    from inbox.services import notify
    if getattr(obj, 'author_id', None):
        notify(obj.author, text, '/contributeur/')


def approve(obj, reviewer=None):
    if obj.status != obj.Status.PENDING:
        raise ModerationError('Cet élément n\'est pas en attente.')
    check_ready(obj)
    services, _ = _services(obj)
    services.publish(obj)
    obj.review_note = ''
    obj.save(update_fields=['review_note'])
    _notify(obj, f'Ton contenu « {obj.title[:60]} » est publié.')


def reject(obj, note=''):
    if obj.status != obj.Status.PENDING:
        raise ModerationError('Cet élément n\'est pas en attente.')
    obj.status = obj.Status.DRAFT
    obj.review_note = (note or 'Renvoyé par l\'équipe : à revoir avant de republier.')[:300]
    obj.save(update_fields=['status', 'review_note', 'updated_at'])
    _notify(obj, f'« {obj.title[:60]} » est à revoir : {obj.review_note[:90]}')


def withdraw(obj):
    """Le contributeur retire son élément de la file d'attente."""
    if obj.status != obj.Status.PENDING:
        raise ModerationError('Cet élément n\'est pas en attente.')
    obj.status = obj.Status.DRAFT
    obj.save(update_fields=['status', 'updated_at'])


def process_many(items, action, **kw):
    """Applique approve/reject/request_publication à plusieurs éléments sans s'arrêter à la première erreur.
    Retourne {'ok': n, 'published': n, 'pending': n, 'skipped': [(titre, raison)]}."""
    out = {'ok': 0, 'published': 0, 'pending': 0, 'skipped': []}
    for obj in items:
        try:
            res = action(obj, **kw)
        except (ModerationError, Exception) as exc:  # une erreur de service ne doit pas bloquer le reste du lot
            out['skipped'].append((obj.title, str(exc)))
            continue
        out['ok'] += 1
        if res in ('published', 'pending'):
            out[res] += 1
    return out


def publish_all_for(user, contents=None, exams=None):
    """« Publier tous mes brouillons prêts » : chaque brouillon publiable est publié ou mis en attente."""
    from content.models import Content
    from exams.models import Exam
    if contents is None:
        contents = Content.objects.filter(author=user, status=Content.Status.DRAFT)
    if exams is None:
        exams = Exam.objects.filter(author=user, status=Exam.Status.DRAFT)
    res = process_many(list(contents) + list(exams), request_publication, user=user)
    return res
