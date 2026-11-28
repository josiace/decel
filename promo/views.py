from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from core.seo import seo

from . import services


@login_required
def redeem(request):
    error = ''
    if request.method == 'POST':
        try:
            red = services.redeem(request.user, request.POST.get('code', ''))
        except services.PromoError as exc:
            error = str(exc)
        else:
            what = f'{red.value} DC ajoutés à ton portefeuille' if red.kind == 'dc' else f"{red.value} jours d'abonnement offerts"
            messages.success(request, f'Code accepté : {what}.')
            return redirect('promo:redeem')
    ctx = {'error': error, 'history': request.user.promo_redemptions.select_related('code')[:10]}
    ctx.update(seo('Utiliser un code promo.', 'Code promo — DECEL', noindex=True))
    return render(request, 'promo/redeem.html', ctx)
