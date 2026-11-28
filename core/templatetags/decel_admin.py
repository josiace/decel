from django import template

register = template.Library()


@register.simple_tag
def admin_overview():
    """Chiffres clés affichés en haut de l'accueil de l'admin (lecture seule, requêtes légères)."""
    from accounts.models import User
    from content.models import Content
    from exams.models import Exam
    from inbox.models import Thread
    return {
        'to_answer': Thread.objects.filter(staff_unread=True).count(),
        'pending_contents': Content.objects.filter(status=Content.Status.PENDING).count(),
        'pending_exams': Exam.objects.filter(status=Exam.Status.PENDING).count(),
        'users': User.objects.count(),
        'published': Content.objects.filter(status=Content.Status.PUBLISHED).count()
        + Exam.objects.filter(status=Exam.Status.PUBLISHED).count(),
    }


@register.simple_tag
def model_help(opts):
    from core.admin_help import help_for
    return help_for(opts)


@register.simple_tag
def model_help_by_label(app_label, object_name):
    from core.admin_help import HELP
    return HELP.get(f'{app_label}.{object_name.lower()}', '')
