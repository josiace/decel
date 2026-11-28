from .services import get_balance


def balance(request):
    user = getattr(request, 'user', None)
    if user is not None and user.is_authenticated:
        return {'DC_BALANCE': get_balance(user)}
    return {}
