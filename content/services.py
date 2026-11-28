"""Règles d'accès et d'achat des contenus. Les vues ne font que déléguer ici."""
from django.db import transaction
from django.utils import timezone

from wallet import services as wallet

from .models import Completion, Content, Purchase, Review
from .signals import content_completed


class ContentError(Exception):
    """Erreur métier affichable à l'utilisateur."""


def can_access(user, content):
    """Qui peut lire le fichier / le texte d'un contenu.

    - équipe et auteur : toujours ;
    - brouillon : personne d'autre ;
    - publié : gratuit pour tout utilisateur connecté, payant pour ceux qui l'ont acheté ;
    - archivé (retiré du catalogue) : seulement ceux qui l'ont acheté, car ils ont payé.
    """
    if not user.is_authenticated:
        return False
    if user.is_staff or content.author_id == user.pk:
        return True
    if content.status == Content.Status.DRAFT:
        return False
    owned = Purchase.objects.filter(user=user, content=content).exists()
    if content.status == Content.Status.PUBLISHED:
        return content.is_free or owned
    return owned


def access_ids(user, contents):
    """Identifiants des contenus accessibles dans une liste (une requête, pas une par contenu)."""
    if not user.is_authenticated:
        return set()
    ids = {c.pk for c in contents}
    owned = set(Purchase.objects.filter(user=user, content_id__in=ids).values_list('content_id', flat=True))
    result = set()
    for c in contents:
        if user.is_staff or c.author_id == user.pk or c.pk in owned or (c.is_free and c.status == Content.Status.PUBLISHED):
            result.add(c.pk)
    return result


def purchase(user, content):
    """Achète un contenu payant. Rejouable sans risque (double clic) : on ne paie jamais deux fois."""
    with transaction.atomic():
        content = Content.objects.select_for_update().select_related('author').get(pk=content.pk)
        if content.status != Content.Status.PUBLISHED:
            raise ContentError("Ce contenu n'est plus disponible à l'achat.")
        if content.is_free:
            raise ContentError('Ce contenu est gratuit : pas besoin de l\'acheter.')
        existing = Purchase.objects.filter(user=user, content=content).first()
        if existing:
            return existing, False
        try:
            tx = wallet.pay_for_content(user, content.author, content.price_dc,
                                        reference=f'content:{content.pk}', description=content.title)
        except wallet.WalletError as exc:
            raise ContentError(str(exc))
        obj, created = Purchase.objects.get_or_create(
            user=user, content=content, defaults={'price_paid': content.price_dc, 'transaction': tx})
        return obj, created


def mark_completed(user, content):
    if not can_access(user, content):
        raise ContentError("Tu n'as pas accès à ce contenu.")
    if content.author_id == user.pk:
        return False  # on ne gagne rien en terminant son propre contenu
    _, created = Completion.objects.get_or_create(user=user, content=content)
    if created:
        content_completed.send_robust(sender=Content, user=user, content=content)  # un souci de motivation ne doit jamais bloquer la lecture
    return created


def save_review(user, content, rating, comment=''):
    if not can_access(user, content) or content.author_id == user.pk:
        raise ContentError("Tu ne peux noter que les contenus d'autres auteurs auxquels tu as accès.")
    if not isinstance(rating, int) or not 1 <= rating <= 5:
        raise ContentError('La note doit être comprise entre 1 et 5.')
    review, _ = Review.objects.update_or_create(
        user=user, content=content, defaults={'rating': rating, 'comment': (comment or '').strip()[:500]})
    return review


def publish(content):
    if not content.title.strip() or not content.has_material:
        raise ContentError('Ajoute un fichier ou un texte avant de publier.')
    content.status = Content.Status.PUBLISHED
    content.published_at = content.published_at or timezone.now()
    content.save(update_fields=['status', 'published_at', 'updated_at'])


def archive(content):
    content.status = Content.Status.ARCHIVED
    content.save(update_fields=['status', 'updated_at'])
