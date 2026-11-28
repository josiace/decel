from django import forms
from django.utils.text import slugify

from catalog.models import Country, GradeLevel, Subject
from content.validators import validate_upload
from core.images import optimize_image

from .models import Chapter, Exam, Question

MAX_CHOICES = 8


class ExamForm(forms.ModelForm):
    chapter_name = forms.CharField(
        required=False, max_length=100, label='Chapitre',
        widget=forms.TextInput(attrs={'class': 'input', 'list': 'chapters', 'autocomplete': 'off', 'placeholder': 'Ex. : Chapitre 3 : Antibiotiques'}),
        help_text="Facultatif : l'examen apparaît dans la page de ce chapitre (leçon, résumé, TD, vidéo).")

    class Meta:
        model = Exam
        fields = ['title', 'description', 'subject', 'course', 'country', 'grade_level', 'duration_minutes', 'passing_percent']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'input', 'maxlength': 200}),
            'description': forms.Textarea(attrs={'class': 'input', 'rows': 3}),
            'subject': forms.Select(attrs={'class': 'select'}),
            'course': forms.Select(attrs={'class': 'select'}),
            'country': forms.Select(attrs={'class': 'select'}),
            'grade_level': forms.Select(attrs={'class': 'select'}),
            'duration_minutes': forms.NumberInput(attrs={'class': 'input', 'min': 0, 'max': 600, 'inputmode': 'numeric'}),
            'passing_percent': forms.NumberInput(attrs={'class': 'input', 'min': 0, 'max': 100, 'inputmode': 'numeric'}),
        }

    def __init__(self, *args, author=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._author = author
        self.fields['subject'].queryset = Subject.objects.filter(is_active=True)
        self.fields['country'].queryset = Country.objects.filter(is_active=True)
        self.fields['grade_level'].queryset = GradeLevel.objects.filter(is_active=True)
        self.fields['country'].empty_label = 'Tous les pays'
        self.fields['grade_level'].empty_label = 'Toutes les classes'
        self.fields['subject'].empty_label = '— Choisir —'
        owner = author or (self.instance.author if self.instance.pk else None)
        from content.models import Content
        self.fields['course'].queryset = (Content.objects.filter(kind='course', author=owner).exclude(status='archived')
                                          if owner is not None else Content.objects.none())
        self.fields['course'].empty_label = '— Aucun cours lié —'
        if self.instance.pk and self.instance.chapter_id and not self.is_bound:
            self.initial['chapter_name'] = self.instance.chapter.name
        self.order_fields(['title', 'subject', 'grade_level', 'chapter_name'] + [f for f in self.fields if f not in ('title', 'subject', 'grade_level', 'chapter_name')])

    def save(self, commit=True):
        obj = super().save(commit=False)
        if obj.pk is None:
            obj.author = self._author
        obj.slug = slugify(obj.title)[:200] or 'examen'
        name = self.cleaned_data.get('chapter_name')
        chapter = Chapter.get_or_create_for(obj.subject, name, grade=obj.grade_level, user=self._author or obj.author) if name else None
        if chapter is None and obj.course_id and obj.course.chapter_id:
            chapter = obj.course.chapter
        obj.chapter = chapter
        if commit:
            obj.save()
        return obj


class QuestionForm(forms.ModelForm):
    """Question + jusqu'à 8 propositions (champs `choice_text_N` / `choice_ok_N`)."""

    remove_image = forms.BooleanField(required=False, label="Retirer la photo")
    chapter_name = forms.CharField(required=False, max_length=100, label='Chapitre',
                                   widget=forms.TextInput(attrs={'class': 'input', 'list': 'chapters', 'autocomplete': 'off'}),
                                   help_text="Facultatif mais utile : il permet de montrer aux élèves leurs points faibles par chapitre.")

    class Meta:
        model = Question
        fields = ['text', 'image', 'explanation', 'points', 'grading_mode']
        widgets = {
            'text': forms.Textarea(attrs={'class': 'input', 'rows': 3}),
            'image': forms.FileInput(attrs={'class': 'input-file', 'accept': '.jpg,.jpeg,.png,.webp'}),
            'explanation': forms.Textarea(attrs={'class': 'input', 'rows': 3}),
            'points': forms.NumberInput(attrs={'class': 'input', 'min': 1, 'max': 20, 'inputmode': 'numeric'}),
            'grading_mode': forms.Select(attrs={'class': 'select'}),
        }

    def __init__(self, *args, exam=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.exam = exam
        if self.instance.pk and self.instance.chapter_id and not self.is_bound:
            self.fields['chapter_name'].initial = self.instance.chapter.name
        existing = list(self.instance.choices.all()) if self.instance.pk else []
        by_id = {c.pk: c for c in existing}
        self.slots = []
        for i in range(MAX_CHOICES):
            if self.is_bound:
                raw = self.data.get(f'choice_id_{i}', '')
                cid = int(raw) if raw.isdigit() and int(raw) in by_id else None  # jamais un id d'une autre question
                text, ok = self.data.get(f'choice_text_{i}', ''), self.data.get(f'choice_ok_{i}') == 'on'
            else:
                c = existing[i] if i < len(existing) else None
                cid, text, ok = (c.pk if c else None), (c.text if c else ''), bool(c and c.is_correct)
            self.slots.append({'i': i, 'id': cid, 'text': text, 'ok': ok})

    def clean_image(self):
        img = self.cleaned_data.get('image')
        if img and hasattr(img, 'size') and hasattr(img, 'content_type'):
            if not img.name.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')):
                raise forms.ValidationError('Envoie une photo JPG, PNG ou WebP.')
            validate_upload(img)
        return img

    def clean(self):
        data = super().clean()
        filled = [s for s in self.slots if s['text'].strip()]
        if len(filled) < 2:
            raise forms.ValidationError('Ajoute au moins 2 propositions.')
        if not any(s['ok'] for s in filled):
            raise forms.ValidationError('Coche au moins une bonne réponse.')
        if len(filled) > 1 and all(s['ok'] for s in filled):
            raise forms.ValidationError('Toutes les propositions sont cochées justes : vérifie.')
        if any(len(s['text'].strip()) > 500 for s in filled):
            raise forms.ValidationError('Une proposition est trop longue (500 caractères maximum).')
        self._filled = filled
        return data

    def save(self, commit=True):
        from django.db import transaction
        q = super().save(commit=False)
        q.exam = self.exam
        q.chapter = Chapter.get_or_create_for(self.exam.subject, self.cleaned_data.get('chapter_name'), grade=self.exam.grade_level)
        if self.cleaned_data.get('remove_image') and q.image and not self.files.get('image'):
            q.image.delete(save=False)
            q.image = None
        upload = self.files.get('image')
        if upload:
            optimized = optimize_image(upload)
            q.image.save(optimized.name, optimized, save=False)
        with transaction.atomic():
            if q.pk is None:
                q.position = self.exam.questions.count()
            q.save()
            existing = {c.pk: c for c in q.choices.all()}
            kept = set()
            for i, slot in enumerate(self._filled):
                c = existing.get(slot['id'])
                if c and c.pk not in kept:  # même proposition : on garde son identifiant
                    c.text, c.is_correct, c.position = slot['text'].strip(), slot['ok'], i
                    c.save()
                    kept.add(c.pk)
                else:
                    kept.add(q.choices.create(text=slot['text'].strip(), is_correct=slot['ok'], position=i).pk)
            for pk, c in existing.items():
                if pk not in kept:
                    c.delete()  # les anciennes tentatives gardent leur copie figée des bonnes réponses
        return q
