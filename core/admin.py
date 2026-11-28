from django import forms
from django.contrib import admin, messages
from django.utils.html import format_html

from . import themes
from .guides import is_youtube_url
from .models import HelpGuide, HomeImage, Theme


class ThemeForm(forms.ModelForm):
    """Une sélection de couleur par jeton et par mode ; la lisibilité est vérifiée avant d'enregistrer."""

    class Meta:
        model = Theme
        fields = ['name', 'is_default', 'is_selectable']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.groups = []
        by_group = {}
        for key, label, group, _names, _light, _dark in themes.TOKENS:
            if group == themes.GROUP_TYPES and self.instance.pk and not self.instance.is_default:
                continue  # les repères de types viennent du thème du site
            by_group.setdefault(group, []).append((key, label))
        for group, items in by_group.items():
            rows = []
            for key, label in items:
                row = {'label': label, 'fields': []}
                for mode in ('light', 'dark'):
                    name = f'{mode[0]}_{key}'
                    initial = self.instance.values(mode)[key] if self.instance.pk else themes.DEFAULTS[mode][key]
                    self.fields[name] = forms.CharField(
                        label=f'{label} ({themes.MODE_LABEL[mode].lower()})', initial=initial, max_length=7,
                        widget=forms.TextInput(attrs={'type': 'color', 'data-token': key, 'data-mode': mode}))
                    row['fields'].append(self[name])
                rows.append(row)
            self.groups.append((group, rows))

    def clean(self):
        data = super().clean()
        values = {'light': {}, 'dark': {}}
        for key, *_ in themes.TOKENS:
            for mode in ('light', 'dark'):
                name = f'{mode[0]}_{key}'
                if name not in self.fields:
                    values[mode][key] = (self.instance.values(mode) if self.instance.pk else themes.DEFAULTS[mode])[key]
                    continue
                v = (data.get(name) or '').strip()
                if not themes.is_hex(v):
                    self.add_error(name, 'Couleur invalide.')
                    return data
                values[mode][key] = v.upper()
        problems = themes.check_contrast(values['light'], 'light') + themes.check_contrast(values['dark'], 'dark')
        self.warnings = problems   # on prévient, on ne refuse pas : l'administrateur est libre
        self._values = values
        return data

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.light, obj.dark = self._values['light'], self._values['dark']
        if commit:
            obj.save()
        return obj


@admin.register(Theme)
class ThemeAdmin(admin.ModelAdmin):
    form = ThemeForm
    list_display = ['name', 'is_default', 'is_selectable', 'updated_at']
    change_form_template = 'admin/core/theme/change_form.html'
    actions = ['reset_to_original']

    def has_delete_permission(self, request, obj=None):
        return obj is None or not obj.is_default

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        warnings = getattr(form, 'warnings', [])
        if warnings:
            self.message_user(request, 'Thème enregistré. Attention, ces couleurs peuvent être difficiles à lire : ' + ' '.join(warnings),
                              level=messages.WARNING)

    def render_change_form(self, request, context, *args, **kwargs):
        form = context.get('adminform').form
        context['color_groups'] = getattr(form, 'groups', [])
        import json
        context['token_css_json'] = json.dumps({t[0]: t[3] for t in themes.TOKENS})
        return super().render_change_form(request, context, *args, **kwargs)

    @admin.action(description="Remettre les couleurs d'origine (bleu nuit DECEL)")
    def reset_to_original(self, request, queryset):
        for t in queryset:
            t.light, t.dark = {}, {}
            t.save()
        self.message_user(request, f'{queryset.count()} thème(s) remis aux couleurs d\'origine.')


class HomeImageForm(forms.ModelForm):
    image = forms.ImageField(label='Nouvelle image', required=False,
                             help_text="JPG, PNG ou WebP. Elle est réduite et convertie automatiquement. Format paysage conseillé (3:2).")

    class Meta:
        model = HomeImage
        fields = ['slot', 'alt']

    def save(self, commit=True):
        obj = super().save(commit=False)
        up = self.cleaned_data.get('image')
        if up:
            obj.set_image(up)
        if commit:
            obj.save()
        return obj

    def clean(self):
        data = super().clean()
        if not self.instance.pk and not data.get('image'):
            self.add_error('image', 'Choisis une image.')
        return data


@admin.register(HomeImage)
class HomeImageAdmin(admin.ModelAdmin):
    form = HomeImageForm
    list_display = ['__str__', 'apercu', 'updated_at']
    fields = ['slot', 'apercu', 'image', 'alt']
    readonly_fields = ['apercu']

    @admin.display(description='Aperçu')
    def apercu(self, obj):
        if not obj or not obj.pk or not bytes(obj.data or b''):
            return '—'
        from django.urls import reverse
        return format_html('<img src="{}?v={}" style="max-width:260px;border-radius:8px">', reverse('core:home_image', args=[obj.slot]), int(obj.updated_at.timestamp()))


class HelpGuideForm(forms.ModelForm):
    class Meta:
        model = HelpGuide
        fields = ['title', 'summary', 'steps', 'video_url', 'order', 'is_active']

    def clean_video_url(self):
        url = self.cleaned_data['video_url'].strip()
        if url and not is_youtube_url(url):
            raise forms.ValidationError('Seuls les liens YouTube sont acceptés (youtube.com ou youtu.be).')
        return url


@admin.register(HelpGuide)
class HelpGuideAdmin(admin.ModelAdmin):
    form = HelpGuideForm
    list_display = ('title', 'has_video', 'is_active', 'order')
    list_editable = ('is_active', 'order')

    @admin.display(boolean=True, description='Vidéo')
    def has_video(self, obj):
        return bool(obj.video_url)

    def has_add_permission(self, request):
        return False   # les aides correspondent aux outils existants : on modifie, on n'en crée pas

    def has_delete_permission(self, request, obj=None):
        return False   # pour en retirer une, décoche « Affichée »
