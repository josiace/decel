from django.contrib import messages
from core import rules
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect, render

from .forms import AppearanceForm, EmailAuthenticationForm, ProfileForm, RegisterForm


class EmailLoginView(LoginView):
    template_name = 'accounts/login.html'
    authentication_form = EmailAuthenticationForm
    redirect_authenticated_user = True


def register(request):
    if request.user.is_authenticated:
        return redirect('accounts:accueil')
    from engagement import referral
    inviter = referral.find_inviter(request.GET.get('ref') or request.session.get('ref'))
    form = RegisterForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        if inviter and inviter.pk != user.pk:
            user.referred_by = inviter
            user.save(update_fields=['referred_by'])
        request.session.pop('ref', None)
        login(request, user)
        messages.success(request, f'Bienvenue sur DECEL, {user.first_name} !')
        code = form.cleaned_data.get('promo_code')
        if code:
            from promo import services as promo_services
            from promo.models import PromoCode
            try:
                red = promo_services.redeem(user, code)
                messages.success(request, f'Code appliqué : +{red.value} DC.' if red.kind == PromoCode.Kind.DC
                                 else f'Code appliqué : {red.value} jours d’abonnement offerts.')
            except promo_services.PromoError as exc:
                messages.warning(request, f'Compte créé. Code promo non appliqué : {exc}')
        return redirect('accounts:accueil')
    from catalog.models import GradeLevel, Track
    grades = GradeLevel.objects.filter(is_active=True).select_related('track')
    groups = {}
    for g in grades:
        groups.setdefault(g.track, []).append(g)
    selected = form['grade_level'].value()
    return render(request, 'accounts/register.html', {
        'form': form, 'inviter': inviter, 'friend_reward': rules.REFERRED_REWARD_DC, 'grade_groups': [(t, gs) for t, gs in groups.items()], 'selected_grade': str(selected or '')})


@login_required
def accueil(request):
    from engagement.models import ProgressStats
    from engagement.services import effective_streak, level_for
    stats = ProgressStats.objects.filter(user=request.user).first()
    ctx = {'level': level_for(stats.xp) if stats else 1, 'streak': effective_streak(stats) if stats else 0}
    from engagement.services import chapters_to_review, daily_challenge, weekly_goal
    ctx['daily'] = daily_challenge(request.user)
    ctx['weekly'] = weekly_goal(request.user)
    ctx['to_review'] = chapters_to_review(request.user)
    ch = request.user.last_chapter
    if ch:
        g = ch.grade_level
        ctx['resume'] = {'chapter': ch, 'where': ' › '.join(x for x in (ch.subject.name, g.name if g else '') if x)}
    if request.user.is_staff:
        from content.models import Content
        from exams.models import Exam
        ctx['pending_contents'] = Content.objects.filter(status=Content.Status.PENDING).count()
        ctx['pending_exams'] = Exam.objects.filter(status=Exam.Status.PENDING).count()
        ctx['pending_total'] = ctx['pending_contents'] + ctx['pending_exams']
    return render(request, 'accounts/accueil.html', ctx)


@login_required
def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Profil enregistré.')
        return redirect('accounts:profile')
    from billing.services import is_subscriber, subscription_end
    return render(request, 'accounts/profile.html', {
        'form': form, 'subscriber': is_subscriber(request.user), 'sub_end': subscription_end(request.user)})


@login_required
def appearance(request):
    """Mode clair/sombre pour tous ; thème de couleurs et accent personnel pour les abonnés seulement."""
    from billing.services import is_subscriber
    from core.models import Theme
    user = request.user
    subscriber = is_subscriber(user)
    form = AppearanceForm(request.POST or None, initial={
        'theme': user.theme, 'theme_choice': user.theme_choice_id, 'accent_color': user.accent_color or ''})
    if request.method == 'POST' and form.is_valid():
        user.theme = form.cleaned_data['theme']
        fields = ['theme']
        if subscriber:  # contrôle côté serveur : un non-abonné ne peut rien changer d'autre, même en forçant le formulaire
            user.theme_choice = form.cleaned_data['theme_choice']
            user.accent_color = form.cleaned_data['accent_color']
            fields += ['theme_choice', 'accent_color']
        user.save(update_fields=fields)
        messages.success(request, 'Apparence enregistrée.')
        if subscriber and form.accent_warnings:
            messages.info(request, "Ta couleur est bien enregistrée. Elle ressort peu sur le fond : DECEL a adapté les textes pour rester lisible, "
                                   "mais tu peux la changer quand tu veux.")
        return redirect('accounts:appearance')
    return render(request, 'accounts/appearance.html', {
        'form': form, 'subscriber': subscriber, 'themes': Theme.objects.filter(is_selectable=True),
        'current_theme_id': user.theme_choice_id, 'site_theme': Theme.site_theme(),
        'accent': user.accent_color})


@login_required
def creer(request):
    """Page « Créer » : tous les outils de création de contenu au même endroit (contributeurs et admin)."""
    u = request.user
    if not (u.can_create_courses or u.can_create_exams or u.can_manage_catalog):
        return redirect('accounts:accueil')
    todo = 0
    if u.can_create_courses:
        from content.attach import incomplete_for
        todo = len(list(incomplete_for(u)))
    from core.guides import DEFAULT_GUIDES
    from core.models import HelpGuide
    allowed = {'courses': u.can_create_courses, 'any': u.can_create_courses or u.can_create_exams, 'catalog': u.can_manage_catalog}
    who = {key: allowed[w] for key, _t, _s, _st, w in DEFAULT_GUIDES}
    guides = [g for g in HelpGuide.objects.filter(is_active=True) if who.get(g.key)]
    return render(request, 'accounts/creer.html', {'todo': todo, 'guides': guides})
