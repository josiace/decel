import logging

from django.dispatch import receiver

from content.signals import content_completed
from exams.signals import exam_submitted

from . import services

log = logging.getLogger(__name__)


@receiver(content_completed, dispatch_uid='engagement.content_completed')
def _content_completed(sender, user, content, **kwargs):
    services.on_content_completed(user, content)


@receiver(exam_submitted, dispatch_uid='engagement.exam_submitted')
def _exam_submitted(sender, attempt, **kwargs):
    services.on_exam_submitted(attempt)


@receiver(exam_submitted, dispatch_uid='engagement.referral_exam_submitted')
def _referral(sender, attempt, **kwargs):
    from . import referral
    referral.pay_if_due(attempt)
