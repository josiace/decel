from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import render

from .models import DCTransaction
from .services import get_balance


@login_required
def home(request):
    transactions = DCTransaction.objects.filter(wallet__user=request.user)
    page = Paginator(transactions, 20).get_page(request.GET.get('page'))
    return render(request, 'wallet/home.html', {'balance': get_balance(request.user), 'page': page})
