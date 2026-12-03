from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone

from accounts.models import get_user_warehouses
from core.models import ExchangeRate
from inventory.models import StockTransfer
from sales.models import SalesInvoice

ZERO = Decimal('0')


def fmt(value):
    return f'{value:,.2f}'


@login_required
def dashboard(request):
    today = timezone.localdate()
    warehouses = get_user_warehouses(request.user)

    todays = list(
        SalesInvoice.objects
        .filter(
            status=SalesInvoice.Status.CONFIRMED,
            date=today, warehouse__in=warehouses,
        )
        .prefetch_related('items')
    )
    total_usd = sum((inv.total_usd for inv in todays), ZERO)
    total_sdg = sum((inv.total_sdg or ZERO for inv in todays), ZERO)

    drafts = SalesInvoice.objects.filter(
        status=SalesInvoice.Status.DRAFT, warehouse__in=warehouses,
    ).count()
    incoming = StockTransfer.objects.filter(
        status=StockTransfer.Status.SENT, to_warehouse__in=warehouses,
    ).count()

    profile = getattr(request.user, 'profile', None)
    if request.user.is_superuser:
        scope = 'كل الفروع والمخازن'
    elif profile and profile.branch:
        names = '، '.join(w.name for w in warehouses)
        scope = f'{profile.branch.name} - {names}' if names else profile.branch.name
    else:
        scope = 'لم يتم ربط حسابك بفرع أو مخزن بعد'

    context = {
        'rate': ExchangeRate.current(),
        'scope': scope,
        'today': today,
        'invoices_count': len(todays),
        'total_usd': fmt(total_usd),
        'total_sdg': fmt(total_sdg),
        'drafts': drafts,
        'incoming': incoming,
    }
    return render(request, 'web/dashboard.html', context)