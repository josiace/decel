from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Announcement, Message, Notification, Thread

MAX_THREADS_PER_DAY = 5
MAX_BROADCAST = 500


class InboxError(Exception):
    pass


def notify(user, text, url=''):
    return Notification.objects.create(user=user, text=text[:200], url=url[:300])


@transaction.atomic
def start_thread(user, subject, body, *, from_staff=False, sender=None):
    """Ouvre une conversation. Côté utilisateur : limitée à quelques nouvelles conversations par jour."""
    body = (body or '').strip()
    subject = (subject or '').strip()[:120]
    if not body or not subject:
        raise InboxError('Écris un sujet et un message.')
    if not from_staff:
        since = timezone.now() - timezone.timedelta(days=1)
        if Thread.objects.filter(user=user, created_at__gte=since).count() >= MAX_THREADS_PER_DAY:
            raise InboxError('Tu as déjà ouvert plusieurs conversations aujourd\'hui. Réponds dans l\'une d\'elles.')
    thread = Thread.objects.create(user=user, subject=subject)
    add_message(thread, sender or user, body, from_staff=from_staff)
    return thread


@transaction.atomic
def add_message(thread, sender, body, *, from_staff):
    body = (body or '').strip()
    if not body:
        raise InboxError('Le message est vide.')
    if thread.is_closed and not from_staff:
        raise InboxError('Cette conversation est clôturée.')
    msg = Message.objects.create(thread=thread, sender=sender, from_staff=from_staff, body=body[:2000])
    thread.last_message_at = msg.created_at
    thread.user_unread = from_staff
    thread.staff_unread = not from_staff
    thread.save(update_fields=['last_message_at', 'user_unread', 'staff_unread'])
    if from_staff:
        notify(thread.user, f'Nouveau message de l\'équipe : {thread.subject}', thread.get_absolute_url())
    return msg


def broadcast(users, subject, body, sender):
    users = list(users)[:MAX_BROADCAST]
    for u in users:
        start_thread(u, subject, body, from_staff=True, sender=sender)
    return len(users)


def mark_read(thread, *, as_staff):
    field = 'staff_unread' if as_staff else 'user_unread'
    if getattr(thread, field):
        setattr(thread, field, False)
        thread.save(update_fields=[field])


def unread_counts(user):
    return (Thread.objects.filter(user=user, user_unread=True).count(),
            Notification.objects.filter(user=user, read_at__isnull=True).count())


def active_announcements(user):
    """Bandeaux à montrer à cet utilisateur (visiteur anonyme compris)."""
    now = timezone.now()
    qs = Announcement.objects.filter(is_active=True, starts_at__lte=now).filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now))
    auth = getattr(user, 'is_authenticated', False)
    aud = [Announcement.Audience.ALL]
    if not auth:
        aud.append(Announcement.Audience.ANON)
    else:
        from billing.services import is_subscriber
        aud.append(Announcement.Audience.MEMBERS)
        aud.append(Announcement.Audience.SUBSCRIBERS if is_subscriber(user) else Announcement.Audience.FREE)
        if hasattr(user, 'contributor_profile') or user.is_staff:
            aud.append(Announcement.Audience.CONTRIBUTORS)
    return list(qs.filter(audience__in=aud))
