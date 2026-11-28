from django import forms
from django.db.models.fields.files import FieldFile
from django.utils.text import slugify

from catalog.models import Country, GradeLevel, Subject
from exams.models import Chapter
from core.images import optimize_image
from core.pdfopt import is_pdf_name, optimize_pdf
from core.photos2pdf import MAX_PHOTOS, images_to_pdf

from .models import MAX_PRICE_DC, Content, IMAGE_EXT
from .validators import validate_upload


class MultiFileInput(forms.FileInput):
    allow_multiple_selected = True

    def value_from_datadict(self, data, files, name):
        return files.getlist(name) if hasattr(files, 'getlist') else files.get(name)


class MultiFileField(forms.FileField):
    widget = MultiFileInput

    def clean(self, data, initial=None):
        if not data:
            return []
        return [super(MultiFileField, self).clean(f, initial) for f in (data if isinstance(data, (list, tuple)) else [data])]


class ContentForm(forms.ModelForm):
    chapter_name = forms.CharField(
        required=False, max_length=100, label='Chapitre',
        widget=forms.TextInput(attrs={'class': 'input', 'list': 'chapters', 'autocomplete': 'off', 'placeholder': 'Ex. : Chapitre 3 : Antibiotiques'}),
        help_text='Choisis un chapitre de la liste ou écris-en un nouveau. Tout ce qui parle du même chapitre (leçon, résumé, TD, vidéo, examen) s\'y retrouve.')

    class Meta:
        model = Content
        fields = ['title', 'description', 'body', 'file', 'subject', 'course', 'country', 'grade_level', 'academic_year', 'session', 'channel_name', 'price_dc']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'input', 'maxlength': 200}),
            'description': forms.Textarea(attrs={'class': 'input', 'rows': 3}),
            'body': forms.Textarea(attrs={'class': 'input', 'rows': 8}),
            'file': forms.FileInput(attrs={'class': 'input-file', 'accept': '.pdf,.jpg,.jpeg,.png,.webp,.doc,.docx,.ppt,.pptx'}),
            'subject': forms.Select(attrs={'class': 'select'}),
            'course': forms.Select(attrs={'class': 'select'}),
            'country': forms.Select(attrs={'class': 'select'}),
            'grade_level': forms.Select(attrs={'class': 'select'}),
            'academic_year': forms.TextInput(attrs={'class': 'input', 'maxlength': 9, 'placeholder': '2023-2024', 'inputmode': 'numeric'}),
            'session': forms.Select(attrs={'class': 'select'}),
            'price_dc': forms.NumberInput(attrs={'class': 'input', 'min': 0, 'max': MAX_PRICE_DC, 'inputmode': 'numeric'}),
        }

    def __init__(self, *args, kind=None, td=None, author=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._kind, self._td, self._author = kind, td, author
        self.fields['subject'].queryset = Subject.objects.filter(is_active=True)
        self.fields['country'].queryset = Country.objects.filter(is_active=True)
        self.fields['grade_level'].queryset = GradeLevel.objects.filter(is_active=True)
        self.fields['country'].empty_label = 'Tous les pays'
        self.fields['grade_level'].empty_label = 'Toutes les classes'
        self.fields['subject'].empty_label = '— Choisir —'
        kind = kind or (self.instance.kind if self.instance.pk else None)
        owner = author or (self.instance.author if self.instance.pk else None)
        if kind in (Content.Kind.TD, Content.Kind.SUMMARY, Content.Kind.VIDEO) and owner is not None:
            self.fields['course'].queryset = Content.objects.filter(kind=Content.Kind.COURSE, author=owner).exclude(status=Content.Status.ARCHIVED)
            self.fields['course'].empty_label = '— Aucun cours lié —'
            if kind == Content.Kind.VIDEO:
                self.fields['course'].label = 'Cours illustré par la vidéo'
                self.fields['course'].empty_label = '— Aucun cours lié —'
            if kind == Content.Kind.SUMMARY:  # un résumé se rattache à un chapitre, ou au moins à un cours
                self.fields['course'].empty_label = '— Aucun cours lié —'
                self.fields['course'].label = 'Cours résumé (facultatif si tu indiques le chapitre)'
        else:  # un cours n'a pas de cours lié ; un corrigé prend celui de son TD
            del self.fields['course']
        if kind == Content.Kind.VIDEO:   # la vidéo reste sur YouTube : on garde le lien, pas le fichier
            del self.fields['file'], self.fields['price_dc']
            self.fields['video_url'] = forms.URLField(label='Lien YouTube', max_length=200, widget=forms.TextInput(
                attrs={'class': 'input', 'placeholder': 'https://www.youtube.com/watch?v=…', 'inputmode': 'url'}),
                help_text='Colle le lien de la vidéo. Elle reste sur YouTube : le créateur garde ses vues.')
            self.fields['video_url'].required = True
            self.fields['body'].label = 'Notes ou résumé de la vidéo (facultatif)'
            if self.instance.pk and self.instance.youtube_id:
                self.initial['video_url'] = self.instance.watch_url
            self.order_fields(['title', 'video_url', 'channel_name', 'description', 'body'])
        if 'file' in self.fields:
            self.fields['photos'] = MultiFileField(required=False, label='Ou plusieurs photos (assemblées en un seul PDF)', widget=MultiFileInput(
                attrs={'class': 'input-file', 'accept': 'image/*', 'multiple': True}),
                help_text=f"Photographie ton cahier page par page et choisis toutes les photos d'un coup (maximum {MAX_PHOTOS}). Elles deviennent un seul PDF, dans l'ordre choisi.")
        if kind in (Content.Kind.PAST_PAPER, Content.Kind.CORRECTION):   # un ancien sujet couvre toute la matière ; un corrigé suit son TD
            del self.fields['chapter_name']
        elif self.instance.pk and self.instance.chapter_id and not self.is_bound:
            self.initial['chapter_name'] = self.instance.chapter.name
        self.order_fields(['title', 'subject', 'grade_level', 'chapter_name'] + [f for f in self.fields if f not in ('title', 'subject', 'grade_level', 'chapter_name')])
        if kind == Content.Kind.PAST_PAPER:   # un ancien sujet est gratuit, daté, et se titre tout seul
            del self.fields['price_dc']
            self.fields['academic_year'].required = True
            self.fields['session'].required = True
            self.fields['session'].choices = [('', '— Choisir —')] + list(Content.Session.choices)
            self.fields['title'].required = False
            self.fields['title'].help_text = 'Facultatif : sinon « Matière, 2023-2024, 1re session ».'
        else:
            del self.fields['academic_year'], self.fields['session']

    def clean_video_url(self):
        from .video import parse_youtube
        vid = parse_youtube(self.cleaned_data.get('video_url'))
        if not vid:
            raise forms.ValidationError('Ce lien n\'est pas une vidéo YouTube. Copie le lien depuis le bouton « Partager » de YouTube.')
        self._youtube_id = vid
        return self.cleaned_data['video_url']

    def clean_academic_year(self):
        value = (self.cleaned_data.get('academic_year') or '').strip().replace('/', '-').replace(' ', '')
        if not value:
            return value
        parts = value.split('-')
        if len(parts) != 2 or not all(p.isdigit() and len(p) == 4 for p in parts) or int(parts[1]) != int(parts[0]) + 1:
            raise forms.ValidationError('Écris l\'année universitaire ainsi : 2023-2024.')
        return value

    def clean(self):
        data = super().clean()
        if data.get('photos') and data.get('file') and not isinstance(data.get('file'), FieldFile):
            self.add_error('photos', 'Choisis soit un fichier, soit des photos, pas les deux.')
        if self._kind == Content.Kind.COURSE and not data.get('chapter_name') and data.get('title'):
            data['chapter_name'] = data['title'][:100]   # une leçon sans chapitre indiqué devient son propre chapitre
        if self._kind == Content.Kind.SUMMARY and not (data.get('chapter_name') or data.get('course')):
            self.add_error('chapter_name', 'Indique le chapitre de ce résumé (ou choisis le cours résumé).')
        if self._kind == Content.Kind.PAST_PAPER and not data.get('title') and data.get('subject') and data.get('academic_year'):
            sess = Content.Session(data['session']).label if data.get('session') else ''
            data['title'] = ', '.join(p for p in (data['subject'].name, data['academic_year'], sess) if p)[:200]
        if self._kind == Content.Kind.PAST_PAPER and not data.get('title'):
            self.add_error('title', 'Choisis la matière et l\'année pour générer le titre, ou écris-le.')
        return data

    def clean_photos(self):
        photos = self.cleaned_data.get('photos') or []
        if len(photos) > MAX_PHOTOS:
            raise forms.ValidationError(f'Maximum {MAX_PHOTOS} photos à la fois.')
        for f in photos:
            if not f.name.lower().endswith(IMAGE_EXT):
                raise forms.ValidationError(f'« {f.name} » n\'est pas une photo (JPG, PNG ou WebP).')
            validate_upload(f)
        return photos

    def clean_file(self):
        upload = self.cleaned_data.get('file')
        if upload and not isinstance(upload, FieldFile):
            validate_upload(upload)
        return upload

    def save(self, commit=True):
        obj = super().save(commit=False)
        if obj.pk is None:
            obj.kind, obj.td, obj.author = self._kind, self._td, self._author
        if obj.kind in (Content.Kind.PAST_PAPER, Content.Kind.VIDEO):
            obj.price_dc = 0
        if obj.kind == Content.Kind.VIDEO and getattr(self, '_youtube_id', None):
            obj.youtube_id = self._youtube_id
        obj.slug = slugify(obj.title)[:200] or 'contenu'
        if 'chapter_name' in self.fields:
            name = self.cleaned_data.get('chapter_name')
            chapter = Chapter.get_or_create_for(obj.subject, name, grade=obj.grade_level, user=self._author or obj.author) if name else None
            if chapter is None and getattr(obj, 'course', None) is not None and obj.course.chapter_id:
                chapter = obj.course.chapter   # sans chapitre indiqué : celui du cours lié
            obj.chapter = chapter
        photos = self.cleaned_data.get('photos') or []
        upload = self.cleaned_data.get('file')
        if photos and not (upload and not isinstance(upload, FieldFile)):
            pdf = images_to_pdf(photos, name=obj.slug)
            obj.file.save(pdf.name, pdf, save=False)
        elif upload and not isinstance(upload, FieldFile) and upload.name.lower().endswith(IMAGE_EXT):
            optimized = optimize_image(upload)
            obj.file.save(optimized.name, optimized, save=False)
        elif upload and not isinstance(upload, FieldFile) and is_pdf_name(upload.name):
            optimized = optimize_pdf(upload)
            obj.file.save(optimized.name, optimized, save=False)
        if commit:
            obj.save()
        return obj
