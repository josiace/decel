from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.contrib import messages

from accounts.models import User
from billing import services as billing
from billing.models import PaymentRequest, Plan
from core.seo import seo
from engagement.models import ProgressStats, UserBadge
from wallet.services import get_balance

from . import services


def _locked_ctx():
    return {'plans': Plan.objects.filter(is_active=True)}


@login_required
def me(request):
    """Analyses de l'élève. Les chiffres clés sont gratuits ; les graphiques et analyses détaillées sont réservés aux abonnés."""
    data = services.student_data(request.user)
    subscriber = billing.is_subscriber(request.user)
    ctx = {'data': data, 'subscriber': subscriber, 'summary': data['summary']}
    if subscriber:
        ctx['chart_payload'] = services.chart_payload(data)
    else:
        ctx.update(_locked_ctx())
        ctx['data'] = {'summary': data['summary']}  # rien d'autre n'est envoyé au navigateur
    ctx.update(seo('Mes analyses.', 'Mes analyses — DECEL', noindex=True))
    return render(request, 'insights/me.html', ctx)


@login_required
def contributor(request):
    if not (request.user.can_create_courses or request.user.can_create_exams):
        messages.error(request, 'Cette page est réservée aux contributeurs autorisés.')
        return redirect('accounts:accueil')
    data = services.contributor_data(request.user)
    subscriber = billing.is_subscriber(request.user)
    ctx = {'subscriber': subscriber, 'totals': {k: data[k] for k in ('earned', 'sales', 'participants')}}
    if subscriber:
        ctx['data'] = data
    else:
        ctx.update(_locked_ctx())
    ctx.update(seo('Statistiques contributeur.', 'Statistiques — DECEL', noindex=True))
    return render(request, 'insights/contributor.html', ctx)


@staff_member_required
def staff_user(request, pk):
    """Vue de l'équipe : tout ce qu'on sait d'un utilisateur, en graphiques (ouverte depuis la fiche de l'administration)."""
    target = get_object_or_404(User.objects.select_related('country', 'grade_level'), pk=pk)
    data = services.student_data(target)
    stats = ProgressStats.objects.filter(user=target).first()
    ctx = {'target': target, 'data': data, 'summary': data['summary'], 'chart_payload': services.chart_payload(data),
           'balance': get_balance(target), 'subscription_end': billing.subscription_end(target),
           'payments': PaymentRequest.objects.filter(user=target)[:10],
           'badges': UserBadge.objects.filter(user=target).count(), 'stats': stats,
           'recent_attempts': target.attempts.filter(status='submitted').select_related('exam')[:10]}
    if target.can_create_courses or target.can_create_exams:
        ctx['contrib'] = services.contributor_data(target)
    ctx.update(seo('Fiche utilisateur.', f'{target.first_name} — fiche', noindex=True))
    return render(request, 'insights/staff_user.html', ctx)
