from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import manager_required

from .forms_customers import CustomerForm
from .models import Customer, SalesInvoice, SalesInvoiceItem

ZERO = Decimal('0')


def fmt(value):
    return f'{value:,.2f}'


@login_required
def customer_list(request):
    is_manager = request.user.is_superuser
    qs = Customer.objects.all()

    status = request.GET.get('status', '')
    if not is_manager or status not in ('active', 'inactive', 'all'):
        status = 'active'
    if status == 'active':
        qs = qs.filter(is_active=True)
    elif status == 'inactive':
        qs = qs.filter(is_active=False)

    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(phone__icontains=q))

    params = request.GET.copy()
    params.pop('page', None)
    page_obj = Paginator(qs.order_by('name'), 30).get_page(request.GET.get('page'))

    counts, totals = {}, {}
    ids = [c.pk for c in page_obj]
    if is_manager and ids:
        confirmed = SalesInvoice.Status.CONFIRMED
        counts = {
            row['customer']: row['n']
            for row in (
                SalesInvoice.objects
                .filter(customer_id__in=ids, status=confirmed)
                .values('customer').annotate(n=Count('pk'))
            )
        }
        totals = {
            row['invoice__customer']: row['t']
            for row in (
                SalesInvoiceItem.objects
                .filter(invoice__customer_id__in=ids, invoice__status=confirmed)
                .values('invoice__customer')
                .annotate(t=Sum(ExpressionWrapper(
                    F('quantity') * F('unit_price_usd'),
                    output_field=DecimalField(max_digits=18, decimal_places=2),
                )))
            )
        }

    rows = [
        {
            'c': c,
            'count': counts.get(c.pk, 0),
            'total': fmt(totals.get(c.pk) or ZERO),
        }
        for c in page_obj
    ]
    context = {
        'rows': rows,
        'page_obj': page_obj,
        'query': params.urlencode(),
        'is_manager': is_manager,
        'f_q': q,
        'f_status': status,
    }
    return render(request, 'sales/customer_list.html', context)


@login_required
def customer_form(request, pk=None):
    customer = get_object_or_404(Customer, pk=pk) if pk else None

    if request.method == 'POST':
        form = CustomerForm(request.POST, instance=customer, user=request.user)
        if form.is_valid():
            saved = form.save()
            if customer is None:
                messages.success(request, f'تم إضافة العميل «{saved.name}».')
            else:
                messages.success(request, f'تم حفظ بيانات العميل «{saved.name}».')
            return redirect('sales:customer_list')
    else:
        form = CustomerForm(instance=customer, user=request.user)

    return render(request, 'sales/customer_form.html', {
        'form': form, 'customer': customer,
    })


@manager_required
@require_POST
def customer_toggle(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    customer.is_active = not customer.is_active
    customer.save(update_fields=['is_active'])
    state = 'تم تفعيل' if customer.is_active else 'تم إيقاف'
    messages.success(request, f'{state} العميل «{customer.name}».')
    return redirect(request.POST.get('next') or 'sales:customer_list')