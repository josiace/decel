from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.seo import seo

from . import services
from .models import DCPack, PaymentRequest, PaymentSettings, Plan

KINDS = {'recharge': PaymentRequest.Kind.RECHARGE, 'abonnement': PaymentRequest.Kind.SUBSCRIPTION}


@login_required
def home(request):
    ctx = {'packs': DCPack.objects.filter(is_active=True), 'plans': Plan.objects.filter(is_active=True),
           'subscription_end': services.subscription_end(request.user),
           'pending': request.user.payment_requests.filter(status='pending').count()}
    ctx.update(seo('Recharger ses DC et s\'abonner.', 'Recharger et s\'abonner — DECEL', noindex=True))
    return render(request, 'billing/home.html', ctx)


@login_required
def new_request(request, kind, pk):
    if kind not in KINDS:
        return redirect('billing:home')
    model = DCPack if kind == 'recharge' else Plan
    item = get_object_or_404(model, pk=pk, is_active=True)
    cfg = PaymentSettings.load()
    error = ''
    if request.method == 'POST':
        try:
            services.request_payment(request.user, KINDS[kind], item.pk, request.POST.get('method', ''), request.POST.get('reference', ''))
        except services.BillingError as exc:
            error = str(exc)
        else:
            messages.success(request, "Demande envoyée. On vérifie ton paiement et tes DC arrivent ensuite : tu peux suivre l'état ici.")
            return redirect('billing:requests')
    return render(request, 'billing/new_request.html', {'item': item, 'kind': kind, 'cfg': cfg, 'error': error,
                                                        'methods': PaymentRequest.Method.choices,
                                                        'posted': request.POST if request.method == 'POST' else {}})


@login_required
def my_requests(request):
    return render(request, 'billing/requests.html', {'requests': request.user.payment_requests.all()[:30]})
