from django.contrib import messages
from django.core import signing
from django.http import Http404, HttpResponse
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from core.seo import seo

from . import services
from .badges import BADGES
from .models import ProgressStats, UserBadge


@login_required
def progress(request):
    stats, _ = ProgressStats.objects.get_or_create(user=request.user)
    level, into, needed, percent = services.level_progress(stats.xp)
    earned = {b.code: b for b in UserBadge.objects.filter(user=request.user)}
    new_codes = [c for c, b in earned.items() if not b.seen]
    badges = [{'code': c, 'name': n, 'desc': d, 'icon': i, 'earned': c in earned, 'new': c in new_codes}
              for c, n, d, i, _ in BADGES]
    if new_codes:
        UserBadge.objects.filter(user=request.user, code__in=new_codes).update(seen=True)
    _, mine = services.leaderboard('week', me=request.user)
    ctx = {'stats': stats, 'level': level, 'into': into, 'needed': needed, 'percent': percent,
           'streak': services.effective_streak(stats), 'badges': badges, 'earned_count': len(earned),
           'week_rank': mine, 'reco': services.recommend(request.user)}
    ctx.update(seo('Ta progression.', 'Progrès — DECEL', noindex=True))
    return render(request, 'engagement/progress.html', ctx)


@login_required
def leaderboard(request):
    period = 'total' if request.GET.get('periode') == 'total' else 'week'
    lines, mine = services.leaderboard(period, me=request.user)
    stats, _ = ProgressStats.objects.get_or_create(user=request.user)
    ctx = {'lines': lines, 'mine': mine, 'period': period, 'visible': stats.show_in_leaderboard}
    ctx.update(seo('Classement.', 'Classement — DECEL', noindex=True))
    return render(request, 'engagement/leaderboard.html', ctx)


@login_required
@require_POST
def toggle_visibility(request):
    stats, _ = ProgressStats.objects.get_or_create(user=request.user)
    stats.show_in_leaderboard = not stats.show_in_leaderboard
    stats.save(update_fields=['show_in_leaderboard'])
    messages.success(request, 'Tu apparais dans le classement.' if stats.show_in_leaderboard else 'Tu n\'apparais plus dans le classement.')
    return redirect(request.POST.get('next') if request.POST.get('next') in ('/classement/', '/progres/') else 'engagement:progress')


# ------------------------------------------------------------------ parrainage et partage
SHARE_SALT = 'share-result'


def share_token(attempt):
    return signing.dumps(attempt.pk, salt=SHARE_SALT)


def _shared_attempt(token):
    from exams.models import Attempt
    try:
        pk = signing.loads(token, salt=SHARE_SALT)
    except signing.BadSignature:
        raise Http404
    attempt = (Attempt.objects.filter(pk=pk, status=Attempt.Status.SUBMITTED, max_half__gt=0, user__is_active=True)
               .select_related('exam', 'user').first())
    if not attempt:
        raise Http404
    return attempt


def previous_attempt(attempt):
    from exams.models import Attempt
    return (Attempt.objects.filter(user=attempt.user, exam=attempt.exam, status=Attempt.Status.SUBMITTED,
                                   max_half__gt=0, submitted_at__lt=attempt.submitted_at)
            .order_by('-submitted_at').first())


@login_required
def invite(request):
    from . import referral
    code = referral.ensure_code(request.user)
    url = request.build_absolute_uri(f'/invitation/{code}/')
    info = referral.summary(request.user)
    text = (f'Je révise sur DECEL : cours, TD et examens corrigés de ma faculté. '
            f'Rejoins-moi, tu gagnes {info["friend_reward"]} DC après ton premier examen : {url}')
    return render(request, 'engagement/invite.html', {'url': url, 'code': code, 'info': info, 'share_text': text},
                  )


def invitation(request, code):
    from . import referral
    inviter = referral.find_inviter(code)
    if not inviter:
        return redirect('core:home')
    request.session['ref'] = inviter.referral_code
    return render(request, 'engagement/invitation.html', {
        'inviter': inviter, 'reward': referral.rules.REFERRED_REWARD_DC, 'page_url': request.build_absolute_uri()})


def shared_result(request, token):
    from . import referral
    attempt = _shared_attempt(token)
    prev = previous_attempt(attempt)
    delta = attempt.percent - prev.percent if prev else None
    code = referral.ensure_code(attempt.user)
    return render(request, 'engagement/shared_result.html', {
        'attempt': attempt, 'exam': attempt.exam, 'name': attempt.user.first_name or 'Un élève', 'delta': delta,
        'invite_url': f'/invitation/{code}/', 'page_url': request.build_absolute_uri(),
        'image_url': request.build_absolute_uri(f'/partage/{token}/image.png')})


def shared_result_image(request, token):
    from . import shareimage
    attempt = _shared_attempt(token)
    prev = previous_attempt(attempt)
    delta = attempt.percent - prev.percent if prev else None
    png = shareimage.render_png(attempt.user.first_name or 'Un élève', attempt.exam.title.replace('[TEST] ', ''), attempt.percent, delta)
    resp = HttpResponse(png, content_type='image/png')
    resp['Cache-Control'] = 'public, max-age=86400'
    return resp
