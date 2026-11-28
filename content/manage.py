"""Espace contributeur : créer, modifier, publier ses contenus."""
from functools import wraps

from django.contrib import messages
from django import forms
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core import moderation
from wallet.services import split_sale

from . import services
from .forms import ContentForm
from .models import Content
from .services import ContentError
from catalog.models import GradeLevel, Subject
from exams.models import Chapter


def contributor_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.can_create_courses:
            messages.error(request, "Cette page est réservée aux contributeurs autorisés.")
            return redirect('accounts:accueil')
        return view(request, *args, **kwargs)
    return wrapper


def _own_or_404(user, pk):
    content = get_object_or_404(Content, pk=pk)
    if not (user.is_staff or content.author_id == user.pk):
        raise Http404()
    return content


@contributor_required
def mine(request):
    contents = list(Content.objects.filter(author=request.user).select_related('subject')
                    .annotate(sales=Count('purchases')).order_by('-updated_at'))
    from .models import Purchase
    # une seule requête pour tous les achats (avant : une requête par contenu)
    earned = sum(split_sale(price)[0] for price in
                 Purchase.objects.filter(content__author=request.user).values_list('price_paid', flat=True))
    return render(request, 'content/manage_list.html', {'contents': contents, 'earned': earned,
                  'drafts': sum(1 for c in contents if c.status == Content.Status.DRAFT)})


@contributor_required
@require_POST
def publish_all(request):
    res = moderation.publish_all_for(request.user, contents=Content.objects.filter(author=request.user, status=Content.Status.DRAFT), exams=[])
    _report(request, res)
    return redirect('content:mine')


def _report(request, res):
    if res['published']:
        messages.success(request, f"{res['published']} publié(s).")
    if res['pending']:
        messages.success(request, f"{res['pending']} envoyé(s) à l'équipe pour validation.")
    if res['skipped']:
        messages.warning(request, f"{len(res['skipped'])} laissé(s) en brouillon : " + ' · '.join(f'{t} ({r})' for t, r in res['skipped'][:5]))
    if not res['ok'] and not res['skipped']:
        messages.info(request, 'Aucun brouillon à publier.')


def chapter_options(subject_id, grade_id):
    """Les chapitres déjà créés pour cette matière et cette classe (proposés à l'écriture, pour éviter les doublons)."""
    if not str(subject_id or '').isdigit():
        return []
    qs = Chapter.objects.filter(subject_id=int(subject_id))
    qs = qs.filter(grade_level_id=int(grade_id)) if str(grade_id or '').isdigit() else qs.filter(grade_level__isnull=True)
    return [c.label for c in sorted(qs, key=lambda c: c.sort_key)][:200]


@contributor_required
def chapters_json(request):
    return JsonResponse({'chapters': chapter_options(request.GET.get('matiere'), request.GET.get('classe'))})


def remember_context(request, subject_id, grade_id, chapter_label):
    """Garde en session le dernier chapitre utilisé : le prochain formulaire s'ouvre déjà rempli."""
    request.session['last_ctx'] = {'subject': subject_id, 'grade_level': grade_id, 'chapter_name': chapter_label}


def _chapter_initial(request):
    """?chapitre=12 (bouton « Ajouter à ce chapitre ») ou, à défaut, le dernier chapitre utilisé : tout est déjà rempli."""
    raw = request.GET.get('chapitre', '')
    ch = Chapter.objects.filter(pk=int(raw)).first() if raw.isdigit() else None
    if ch is None:
        return dict(request.session.get('last_ctx') or {}) if request.method == 'GET' else {}
    return {'subject': ch.subject_id, 'grade_level': ch.grade_level_id, 'chapter_name': ch.label}


class AddContextForm(forms.Form):
    subject = forms.ModelChoiceField(Subject.objects.none(), label='Matière', empty_label='— Choisir —')
    grade_level = forms.ModelChoiceField(GradeLevel.objects.none(), label='Classe', empty_label='— Choisir —')
    chapter_name = forms.CharField(label='Chapitre', max_length=100, widget=forms.TextInput(attrs={
        'class': 'input', 'list': 'chapters', 'placeholder': 'Chapitre 3 - Antibiotiques', 'autocomplete': 'off'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['subject'].queryset = Subject.objects.filter(is_active=True)
        self.fields['grade_level'].queryset = GradeLevel.objects.filter(is_active=True).select_related('track')
        for name in ('subject', 'grade_level'):
            self.fields[name].widget.attrs['class'] = 'select'
        self.fields['grade_level'].label_from_instance = lambda g: f'{g.track.name} · {g.name}' if g.track_id else g.name


@contributor_required
def add(request):
    """Point d'entrée unique : 1) où (matière, classe, chapitre) 2) quoi (cours, résumé, TD, vidéo, dépôt de PDF)."""
    ctx = request.session.get('last_ctx') or {}
    changing = request.GET.get('changer') or request.method == 'POST' or not ctx
    chapter = None
    form = AddContextForm(request.POST or None, initial=ctx if request.method != 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        chapter = Chapter.get_or_create_for(d['subject'], d['chapter_name'], grade=d['grade_level'], user=request.user)
        remember_context(request, d['subject'].pk, d['grade_level'].pk, chapter.label)
        return redirect(f"{request.path}?chapitre={chapter.pk}")
    raw = request.GET.get('chapitre', '')
    if raw.isdigit() and not changing_requested(request):
        chapter = Chapter.objects.filter(pk=int(raw)).select_related('subject', 'grade_level__track').first()
        if chapter:
            remember_context(request, chapter.subject_id, chapter.grade_level_id, chapter.label)
            changing = False
    elif ctx and not request.GET.get('changer'):
        chapter = Chapter.objects.filter(subject_id=ctx.get('subject'), grade_level_id=ctx.get('grade_level')).filter(
            name__iexact=Chapter.parse_name(ctx.get('chapter_name', ''))[1]).select_related('subject', 'grade_level__track').first()
        changing = chapter is None
    sub = form['subject'].value() or ctx.get('subject')
    gr = form['grade_level'].value() or ctx.get('grade_level')
    return render(request, 'content/add.html', {
        'form': form, 'chapter': chapter, 'changing': changing or chapter is None, 'chapter_options': chapter_options(sub, gr),
        'can_exam': request.user.can_create_exams})


def changing_requested(request):
    return bool(request.GET.get('changer'))


@contributor_required
def create(request, kind):
    kind = {'resume': Content.Kind.SUMMARY, 'ancien-sujet': Content.Kind.PAST_PAPER, 'video': Content.Kind.VIDEO}.get(kind, kind)
    if kind not in (Content.Kind.COURSE, Content.Kind.TD, Content.Kind.SUMMARY, Content.Kind.PAST_PAPER, Content.Kind.VIDEO):
        raise Http404()
    form = ContentForm(request.POST or None, request.FILES or None, kind=kind, author=request.user, initial=_chapter_initial(request))
    if request.method == 'POST' and form.is_valid():
        obj = form.save()
        if obj.chapter_id and kind != Content.Kind.PAST_PAPER:
            remember_context(request, obj.subject_id, obj.grade_level_id, obj.chapter.label)
        messages.success(request, 'Enregistré en brouillon. Relis-le puis publie-le.')
        return redirect('content:edit', pk=obj.pk)
    return render(request, 'content/manage_form.html', {'form': form, 'kind_label': dict(Content.Kind.choices)[kind], 'is_new': True,
                                                        'chapter_options': chapter_options(form['subject'].value(), form['grade_level'].value())})


@contributor_required
def create_correction(request, td_pk):
    td = get_object_or_404(Content, pk=td_pk, kind__in=[Content.Kind.TD, Content.Kind.PAST_PAPER])
    if not (request.user.is_staff or td.author_id == request.user.pk):
        raise Http404()
    initial = {'subject': td.subject_id, 'country': td.country_id, 'grade_level': td.grade_level_id,
               'title': f'Corrigé : {td.title}'}
    form = ContentForm(request.POST or None, request.FILES or None, initial=initial,
                       kind=Content.Kind.CORRECTION, td=td, author=td.author)
    if request.method == 'POST' and form.is_valid():
        obj = form.save()
        messages.success(request, 'Corrigé enregistré en brouillon.')
        return redirect('content:edit', pk=obj.pk)
    return render(request, 'content/manage_form.html', {'form': form, 'kind_label': 'Corrigé', 'is_new': True, 'td': td})


@contributor_required
def edit(request, pk):
    content = _own_or_404(request.user, pk)
    form = ContentForm(request.POST or None, request.FILES or None, instance=content)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Modifications enregistrées.')
        return redirect('content:edit', pk=content.pk)
    return render(request, 'content/manage_form.html', {
        'form': form, 'content': content, 'kind_label': content.get_kind_display(), 'is_new': False,
        'sales': content.purchases.count(), 'chapter_options': chapter_options(content.subject_id, content.grade_level_id)})


@contributor_required
@require_POST
def action(request, pk):
    content = _own_or_404(request.user, pk)
    what = request.POST.get('action')
    try:
        if what == 'publish':
            try:
                result = moderation.request_publication(content, request.user)
            except moderation.ModerationError as exc:
                raise ContentError(str(exc))
            messages.success(request, 'Publié : visible par les élèves.' if result == 'published'
                             else "Envoyé à l'équipe pour validation. Il sera visible dès qu'il est validé.")
        elif what == 'withdraw':
            try:
                moderation.withdraw(content)
            except moderation.ModerationError as exc:
                raise ContentError(str(exc))
            messages.success(request, 'Retiré de la file de validation : il est redevenu un brouillon.')
        elif what == 'archive':
            services.archive(content)
            messages.success(request, "Retiré du catalogue. Ceux qui l'ont acheté le gardent.")
        elif what == 'delete':
            if content.purchases.exists() or content.status == Content.Status.PUBLISHED:
                raise ContentError("Impossible de supprimer un contenu publié ou déjà acheté : archive-le plutôt.")
            if content.file:
                content.file.delete(save=False)
            content.delete()
            messages.success(request, 'Contenu supprimé.')
            return redirect('content:mine')
        else:
            raise ContentError('Action inconnue.')
    except ContentError as exc:
        messages.error(request, str(exc))
    return redirect('content:edit', pk=content.pk)
