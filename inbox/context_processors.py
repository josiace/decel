from . import services


def inbox(request):
    """Pastilles « non lu » de la barre du haut et bandeaux d'annonce de la page."""
    user = getattr(request, 'user', None)
    out = {'ANNOUNCEMENTS': []}
    if user is not None and user.is_authenticated:
        out['UNREAD_MESSAGES'], out['UNREAD_NOTIFS'] = services.unread_counts(user)
    dismissed = {i for i in request.COOKIES.get('dismissed_ann', '').split(',') if i.isdigit()}
    installed = request.COOKIES.get('decel_installed') == '1'
    out['ANNOUNCEMENTS'] = [a for a in services.active_announcements(user)
                            if (str(a.pk) not in dismissed or not a.dismissible) and not (installed and a.hide_if_installed)]
    return out
