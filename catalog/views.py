from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from .forms import CountryForm, GradeLevelForm, SubjectForm, TrackForm
from .models import Country, GradeLevel, Subject, Track

KINDS = {
    'subject': (SubjectForm, 'Matière ajoutée'),
    'country': (CountryForm, 'Pays ajouté'),
    'grade': (GradeLevelForm, 'Année ajoutée'),
    'track': (TrackForm, 'Faculté ajoutée'),
}


@login_required
def catalogue(request):
    """Création rapide des matières, pays et niveaux par les contributeurs."""
    if not request.user.can_manage_catalog:
        messages.error(request, 'Cette page est réservée aux contributeurs.')
        return redirect('accounts:accueil')

    next_url = request.POST.get('next') or request.GET.get('next') or ''
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        next_url = ''

    bound = {}
    if request.method == 'POST':
        kind = request.POST.get('kind')
        if kind in KINDS:
            form_cls, ok_message = KINDS[kind]
            form = form_cls(request.POST)
            if form.is_valid():
                item = form.save(commit=False)
                item.created_by = request.user
                item.save()
                messages.success(request, f'{ok_message} : {item.name}.')
                return redirect(next_url or request.path)
            bound[kind] = form

    return render(request, 'catalog/catalogue.html', {
        'subject_form': bound.get('subject') or SubjectForm(),
        'country_form': bound.get('country') or CountryForm(),
        'grade_form': bound.get('grade') or GradeLevelForm(),
        'track_form': bound.get('track') or TrackForm(),
        'tracks': Track.objects.filter(is_active=True),
        'subjects': Subject.objects.filter(is_active=True),
        'countries': Country.objects.filter(is_active=True),
        'grades': GradeLevel.objects.filter(is_active=True).select_related('track'),
        'next': next_url,
        'open_kind': next(iter(bound), request.GET.get('open', '')),
    })
