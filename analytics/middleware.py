import logging

from .services import record_pageview

log = logging.getLogger(__name__)


class PageviewMiddleware:
    """Enregistre les pages vues publiques. Toute erreur de mesure est ignorée : la page s'affiche quoi qu'il arrive."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            record_pageview(request, response)
        except Exception:
            log.exception('analytics: échec de record_pageview')
        return response
