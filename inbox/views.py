from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from core.seo import seo

from . import services
from .models import Announcement, Notification, Thread

COOKIE = 'dismissed_ann'


def _private(request, title):
    return seo('', title, noindex=True)


@login_required
def inbox(request):
    threads = list(Thread.objects.filter(user=request.user).prefetch_related('messages')[:100])
    for t in threads:
        last = list(t.messages.all())[-1:]
        t.preview = last[0].body[:90] if last else ''
    ctx = {'threads': threads}
    ctx.update(_private(request, 'Messages — DECEL'))
    return render(request, 'inbox/inbox.html', ctx)


@login_required
def thread(request, pk):
    t = get_object_or_404(Thread, pk=pk, user=request.user)
    if request.method == 'POST':
        try:
            services.add_message(t, request.user, request.POST.get('body'), from_staff=False)
            return redirect(t)
        except services.InboxError as e:
            messages.error(request, str(e))
    services.mark_read(t, as_staff=False)
    ctx = {'thread': t, 'msgs': list(t.messages.all())}
    ctx.update(_private(request, f'{t.subject} — DECEL'))
    return render(request, 'inbox/thread.html', ctx)


@login_required
def new(request):
    if request.method == 'POST':
        try:
            t = services.start_thread(request.user, request.POST.get('subject'), request.POST.get('body'))
            messages.success(request, 'Message envoyé. L\'équipe te répondra ici.')
            return redirect(t)
        except services.InboxError as e:
            messages.error(request, str(e))
    ctx = {'subject': request.POST.get('subject', ''), 'body': request.POST.get('body', '')}
    ctx.update(_private(request, 'Écrire à l\'équipe — DECEL'))
    return render(request, 'inbox/new.html', ctx)


@login_required
def notifications(request):
    items = list(Notification.objects.filter(user=request.user)[:50])
    unread = [n.pk for n in items if n.read_at is None]
    for n in items:
        n.was_unread = n.read_at is None
    if unread:
        Notification.objects.filter(pk__in=unread).update(read_at=timezone.now())
    ctx = {'items': items}
    ctx.update(_private(request, 'Notifications — DECEL'))
    return render(request, 'inbox/notifications.html', ctx)


@require_POST
def dismiss(request, pk):
    ann = get_object_or_404(Announcement, pk=pk, dismissible=True)
    ids = [i for i in request.COOKIES.get(COOKIE, '').split(',') if i.isdigit()][-20:]
    if str(ann.pk) not in ids:
        ids.append(str(ann.pk))
    nxt = request.POST.get('next') or '/'
    if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        nxt = '/'
    resp = redirect(nxt)
    resp.set_cookie(COOKIE, ','.join(ids), max_age=60 * 60 * 24 * 90, samesite='Lax')
    return resp
