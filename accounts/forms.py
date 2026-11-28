from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm

from catalog.models import Country, GradeLevel

from .models import User


class EmailAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(label='E-mail', widget=forms.EmailInput(
        attrs={'class': 'input', 'autocomplete': 'email', 'autofocus': True, 'inputmode': 'email'}))
    password = forms.CharField(label='Mot de passe', strip=False, widget=forms.PasswordInput(
        attrs={'class': 'input', 'autocomplete': 'current-password'}))
    error_messages = {
        'invalid_login': "E-mail ou mot de passe incorrect.",
        'inactive': "Ce compte est désactivé.",
    }


class RegisterForm(forms.ModelForm):
    password1 = forms.CharField(label='Mot de passe', strip=False,
                                widget=forms.PasswordInput(attrs={'class': 'input', 'autocomplete': 'new-password'}),
                                help_text='8 caractères minimum.')
    password2 = forms.CharField(label='Confirmer le mot de passe', strip=False,
                                widget=forms.PasswordInput(attrs={'class': 'input', 'autocomplete': 'new-password'}))

    promo_code = forms.CharField(label='Code promo', required=False, max_length=40,
                                 widget=forms.TextInput(attrs={'class': 'input', 'autocapitalize': 'characters', 'placeholder': 'BIENVENUE'}),
                                 help_text='Un code peut offrir des DC ou des jours d’abonnement.')
    accept_terms = forms.BooleanField(label="J'accepte les conditions d'utilisation", required=True,
                                      error_messages={'required': 'Accepte les conditions pour continuer.'})

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email', 'phone_number', 'country', 'grade_level']
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'input', 'autocomplete': 'given-name'}),
            'last_name': forms.TextInput(attrs={'class': 'input', 'autocomplete': 'family-name'}),
            'email': forms.EmailInput(attrs={'class': 'input', 'autocomplete': 'email', 'inputmode': 'email'}),
            'phone_number': forms.TextInput(attrs={'class': 'input', 'autocomplete': 'tel', 'inputmode': 'tel'}),
            'country': forms.Select(attrs={'class': 'select'}),
            'grade_level': forms.RadioSelect(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['grade_level'].required = True
        self.fields['country'].queryset = Country.objects.filter(is_active=True)
        self.fields['grade_level'].queryset = GradeLevel.objects.filter(is_active=True)
        self.fields['country'].empty_label = '— Choisir —'
        self.fields['grade_level'].empty_label = None

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Un compte existe déjà avec cet e-mail.')
        return email

    def clean(self):
        data = super().clean()
        p1, p2 = data.get('password1'), data.get('password2')
        if p1 and p2 and p1 != p2:
            self.add_error('password2', 'Les deux mots de passe ne correspondent pas.')
        elif p1:
            candidate = User(email=data.get('email', ''), first_name=data.get('first_name', ''),
                             last_name=data.get('last_name', ''))
            try:
                password_validation.validate_password(p1, candidate)
            except forms.ValidationError as exc:
                self.add_error('password1', exc)
        return data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data['password1'])
        if commit:
            user.save()
        return user


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'phone_number', 'country', 'grade_level']
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'input'}),
            'last_name': forms.TextInput(attrs={'class': 'input'}),
            'phone_number': forms.TextInput(attrs={'class': 'input', 'inputmode': 'tel'}),
            'country': forms.Select(attrs={'class': 'select'}),
            'grade_level': forms.Select(attrs={'class': 'select'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['country'].queryset = Country.objects.filter(is_active=True)
        self.fields['grade_level'].queryset = GradeLevel.objects.filter(is_active=True)


class AppearanceForm(forms.Form):
    """Apparence personnelle : mode pour tous ; thème et accent réservés aux abonnés (contrôlé dans la vue)."""

    theme = forms.ChoiceField(label='Mode', choices=User.THEMES, widget=forms.RadioSelect)
    theme_choice = forms.ModelChoiceField(label='Thème de couleurs', queryset=None, required=False, empty_label='Thème du site',
                                          widget=forms.RadioSelect)
    accent_color = forms.CharField(label="Couleur d'accent", required=False, max_length=7,
                                   widget=forms.TextInput(attrs={'type': 'color'}))
    reset_accent = forms.BooleanField(required=False, label="Revenir à l'accent du thème")

    def __init__(self, *args, **kwargs):
        from core.models import Theme
        super().__init__(*args, **kwargs)
        self.fields['theme_choice'].queryset = Theme.objects.filter(is_selectable=True)
        self.accent_warnings = []

    def clean(self):
        from core import themes
        from core.models import Theme
        data = super().clean()
        if data.get('reset_accent'):
            data['accent_color'] = ''
        accent = (data.get('accent_color') or '').strip()
        if accent:
            if not themes.is_hex(accent):
                self.add_error('accent_color', 'Couleur invalide.')
            else:
                chosen = data.get('theme_choice') or Theme.site_theme()
                # libre choix : on n'en refuse aucune ; on prévient seulement (message dans la vue)
                self.accent_warnings = themes.accent_problems(chosen.light if chosen else {}, chosen.dark if chosen else {}, accent)
                data['accent_color'] = accent.upper()
        return data
