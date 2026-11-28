from django import forms

from .models import Country, GradeLevel, Subject, Track


class _UniqueNameMixin:
    """Refuse les doublons sans tenir compte des majuscules."""

    def clean_name(self):
        name = ' '.join(self.cleaned_data['name'].split())
        model = self._meta.model
        if model.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Cet élément existe déjà : choisis-le dans la liste.')
        return name


class SubjectForm(_UniqueNameMixin, forms.ModelForm):
    class Meta:
        model = Subject
        fields = ['name', 'icon', 'description']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'input', 'placeholder': 'Ex : Biochimie'}),
            'icon': forms.TextInput(attrs={'class': 'input', 'placeholder': 'Un emoji, ex : 🧪 (facultatif)'}),
            'description': forms.Textarea(attrs={'class': 'input', 'rows': 2, 'placeholder': 'Facultatif'}),
        }


class CountryForm(_UniqueNameMixin, forms.ModelForm):
    class Meta:
        model = Country
        fields = ['name', 'code']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'input', 'placeholder': 'Ex : Guinée'}),
            'code': forms.TextInput(attrs={'class': 'input', 'placeholder': 'Ex : GIN', 'maxlength': 3}),
        }

    def clean_code(self):
        code = self.cleaned_data['code'].strip().upper()
        if Country.objects.filter(code=code).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Ce code est déjà utilisé.')
        return code


class TrackForm(_UniqueNameMixin, forms.ModelForm):
    class Meta:
        model = Track
        fields = ['name', 'order']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'input', 'placeholder': 'Ex : Médecine, Pharmacie'}),
            'order': forms.NumberInput(attrs={'class': 'input', 'placeholder': '0'}),
        }


class GradeLevelForm(forms.ModelForm):
    class Meta:
        model = GradeLevel
        fields = ['track', 'name', 'order']
        widgets = {
            'track': forms.Select(attrs={'class': 'select'}),
            'name': forms.TextInput(attrs={'class': 'input', 'placeholder': 'Ex : 3e année, Terminale'}),
            'order': forms.NumberInput(attrs={'class': 'input', 'placeholder': '0'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['track'].queryset = Track.objects.filter(is_active=True)
        self.fields['track'].empty_label = '— Valable pour toutes les facultés —'

    def clean_name(self):
        return ' '.join(self.cleaned_data['name'].split())

    def clean(self):
        data = super().clean()
        name, track = data.get('name'), data.get('track')
        if name and GradeLevel.objects.filter(name__iexact=name, track=track).exclude(pk=self.instance.pk).exists():
            self.add_error('name', 'Cette classe existe déjà dans cette faculté : choisis-la dans la liste.')
        return data
