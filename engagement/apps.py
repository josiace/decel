from django.apps import AppConfig


class EngagementConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'engagement'
    verbose_name = 'Motivation'

    def ready(self):
        from . import receivers  # noqa: F401  (branche les signaux)
