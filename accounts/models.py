from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create(self, email, password, **extra):
        if not email:
            raise ValueError("L'adresse e-mail est obligatoire.")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra):
        extra.setdefault('is_staff', False)
        extra.setdefault('is_superuser', False)
        return self._create(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault('is_staff', True)
        extra.setdefault('is_superuser', True)
        return self._create(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """Compte utilisateur : connexion par e-mail. Rien de métier ici (DC, XP, séries
    vivent dans leurs propres apps) pour que ce modèle reste petit et stable."""

    THEMES = [('auto', 'Automatique'), ('light', 'Clair'), ('dark', 'Sombre')]

    email = models.EmailField('E-mail', unique=True)
    first_name = models.CharField('Prénom', max_length=150)
    last_name = models.CharField('Nom', max_length=150)
    phone_number = models.CharField('Téléphone', max_length=20, blank=True)
    country = models.ForeignKey('catalog.Country', verbose_name='Pays', null=True, blank=True,
                                on_delete=models.SET_NULL, related_name='users')
    grade_level = models.ForeignKey('catalog.GradeLevel', verbose_name='Niveau', null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name='users')
    theme = models.CharField('Mode (clair / sombre)', max_length=5, choices=THEMES, default='auto')
    theme_choice = models.ForeignKey('core.Theme', verbose_name='Thème de couleurs', null=True, blank=True,
                                     on_delete=models.SET_NULL, related_name='users',
                                     help_text='Réservé aux abonnés.')
    accent_color = models.CharField("Couleur d'accent personnelle", max_length=7, blank=True,
                                    help_text='Réservé aux abonnés.')
    referral_code = models.CharField('Code de parrainage', max_length=10, unique=True, null=True, blank=True, editable=False)
    referred_by = models.ForeignKey('self', verbose_name='Invité par', null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name='referrals', editable=False)
    referral_paid_at = models.DateTimeField('Prime de parrainage versée le', null=True, blank=True, editable=False)
    last_chapter = models.ForeignKey('exams.Chapter', verbose_name='Dernier chapitre ouvert', null=True, blank=True,
                                     on_delete=models.SET_NULL, related_name='+', editable=False)
    last_chapter_at = models.DateTimeField('Ouvert le', null=True, blank=True, editable=False)
    is_active = models.BooleanField('Actif', default=True)
    is_staff = models.BooleanField('Accès administration', default=False)
    date_joined = models.DateTimeField('Inscrit le', default=timezone.now)

    objects = UserManager()
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['first_name', 'last_name']

    class Meta:
        verbose_name = 'Utilisateur'
        verbose_name_plural = 'Utilisateurs'
        ordering = ['-date_joined']

    def __str__(self):
        return self.email

    def get_full_name(self):
        return f'{self.first_name} {self.last_name}'.strip()

    def get_short_name(self):
        return self.first_name

    @property
    def is_contributor(self):
        """Propriété (pas une méthode) : impossible d'oublier les parenthèses."""
        profile = getattr(self, 'contributor_profile', None)
        return bool(profile and profile.is_active)

    @property
    def can_create_courses(self):
        if self.is_staff:
            return True
        profile = getattr(self, 'contributor_profile', None)
        return bool(profile and profile.is_active and profile.can_create_courses)

    @property
    def can_create_exams(self):
        if self.is_staff:
            return True
        profile = getattr(self, 'contributor_profile', None)
        return bool(profile and profile.is_active and profile.can_create_exams)

    @property
    def publishes_directly(self):
        """Équipe ou contributeur de confiance : sa publication n'attend pas de validation."""
        if self.is_staff:
            return True
        profile = getattr(self, 'contributor_profile', None)
        return bool(profile and profile.is_active and profile.is_trusted)

    @property
    def can_manage_catalog(self):
        return self.is_staff or self.is_contributor


class ContributorProfile(models.Model):
    """Droits d'un contributeur : trois droits séparés, activables un par un."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='contributor_profile')
    is_active = models.BooleanField('Actif', default=True)
    can_create_courses = models.BooleanField('Peut créer des cours et TD', default=True)
    can_create_exams = models.BooleanField('Peut créer des examens', default=True)
    can_create_community_content = models.BooleanField('Peut publier du contenu communautaire', default=True)
    is_trusted = models.BooleanField('De confiance (publie sans validation)', default=False,
                                     help_text='Coché : ses cours, TD, résumés et examens sont publiés tout de suite. Sinon ils attendent ta validation.')
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')

    class Meta:
        verbose_name = 'Contributeur'
        verbose_name_plural = 'Contributeurs'

    def __str__(self):
        return f'Contributeur {self.user.email}'
