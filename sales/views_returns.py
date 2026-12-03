from decimal import Decimal, ROUND_HALF_UP

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import get_user_warehouses

from .forms_returns import ReturnForm
from .models import SalesInvoice, SalesReturn, SalesReturnItem
from .views import _filters, fmt, parse_day, scoped_invoices

ZERO = Decimal('0')
CENT = Decimal('0.01')


def scoped_returns(user):
    """مرتجعات مخازن المستخدم فقط (المدير: الكل)"""
    return (
        SalesReturn.objects
        .filter(invoice__warehouse__in=get_user_warehouses(user))
        .select_related(
            'invoice__customer', 'invoice__warehouse__branch', 'created_by',
        )
    )


def returnable_lines(invoice):
    """بنود الفاتورة مع المباع والمرتجع سابقاً (المعتمد) والمتاح للإرجاع"""
    items = list(invoice.items.select_related('product'))
    returned = {
        row['invoice_item']: row['t']
        for row in (
            SalesReturnItem.objects
            .filter(
                invoice_item__invoice=invoice,
                sales_return__status=SalesReturn.Status.CONFIRMED,
            )
            .values('invoice_item')
            .annotate(t=Sum('quantity'))
        )
    }
    lines = []
    for item in items:
        done = returned.get(item.pk, ZERO)
        lines.append({
            'item': item,
            'sold': item.quantity,
            'returned': done,
            'remaining': item.quantity - done,
        })
    return lines


# ------------------------------------------------------------
# القائمة
# ------------------------------------------------------------
def _return_filters(request, qs):
    status = request.GET.get('status', '')
    if status not in SalesReturn.Status.values:
        status = ''
    q = request.GET.get('q', '').strip()
    d_from = parse_day(request.GET.get('from', ''))
    d_to = parse_day(request.GET.get('to', ''))

    if status:
        qs = qs.filter(status=status)
    if q:
        up = q.upper()
        cond = Q(invoice__customer__name__icontains=q)
        if up.startswith('SI-') and up[3:].isdigit():
            cond |= Q(invoice_id=int(up[3:]))
        else:
            code = up.removeprefix('SR-')
            if code.isdigit():
                cond |= Q(pk=int(code))
        qs = qs.filter(cond)
    if d_from:
        qs = qs.filter(date__gte=d_from)
    if d_to:
        qs = qs.filter(date__lte=d_to)

    params = request.GET.copy()
    params.pop('page', None)
    page_obj = Paginator(qs, 20).get_page(request.GET.get('page'))
    return page_obj, {
        'query': params.urlencode(),
        'f_status': status,
        'f_q': q,
        'f_from': d_from.isoformat() if d_from else '',
        'f_to': d_to.isoformat() if d_to else '',
    }


@login_required
def return_list(request):
    qs = scoped_returns(request.user).prefetch_related(
        'items__invoice_item',
    )
    page_obj, ctx = _return_filters(request, qs)
    rows = [
        {'r': r, 'usd': fmt(r.refund_usd), 'sdg': fmt(r.refund_sdg)}
        for r in page_obj
    ]
    context = {
        'rows': rows, 'page_obj': page_obj,
        'statuses': SalesReturn.Status.choices, **ctx,
    }
    return render(request, 'sales/return_list.html', context)


# ------------------------------------------------------------
# اختيار الفاتورة
# ------------------------------------------------------------
@login_required
def return_pick(request):
    qs = (
        scoped_invoices(request.user)
        .filter(status=SalesInvoice.Status.CONFIRMED)
        .prefetch_related('items')
    )
    page_obj, ctx = _filters(request, qs, 'SI-')
    rows = [
        {'inv': inv, 'usd': fmt(inv.total_usd), 'sdg': fmt(inv.total_sdg)}
        for inv in page_obj
    ]
    return render(request, 'sales/return_pick.html', {
        'rows': rows, 'page_obj': page_obj, **ctx,
    })


# ------------------------------------------------------------
# إنشاء / تعديل مسودة
# ------------------------------------------------------------
def _build_rows(form, lines):
    rows = []
    for line in lines:
        item = line['item']
        rows.append({
            'name': item.product.name,
            'code': item.product.code,
            'sold': fmt(line['sold']),
            'returned': fmt(line['returned']),
            'remaining': fmt(line['remaining']),
            'remaining_raw': str(line['remaining']),
            'can': line['remaining'] > 0,
            'price': str(item.effective_price_usd),
            'unit_usd': fmt(item.effective_price_usd),
            'field': form[f'qty_{item.pk}'],
        })
    return rows


@login_required
def return_form(request, invoice_pk=None, pk=None):
    user = request.user

    sales_return = None
    if pk is not None:
        sales_return = get_object_or_404(scoped_returns(user), pk=pk)
        if sales_return.status != SalesReturn.Status.DRAFT:
            messages.error(request, 'لا يمكن تعديل مرتجع غير مسودة.')
            return redirect('sales:return_detail', pk=pk)
        invoice = sales_return.invoice
    else:
        invoice = get_object_or_404(scoped_invoices(user), pk=invoice_pk)

    if invoice.status != SalesInvoice.Status.CONFIRMED:
        messages.error(request, 'يمكن الإرجاع من الفواتير المعتمدة فقط.')
        return redirect('sales:invoice_detail', pk=invoice.pk)

    lines = returnable_lines(invoice)
    if not any(line['remaining'] > 0 for line in lines):
        messages.warning(request, 'تم إرجاع كل بنود هذه الفاتورة بالكامل.')
        return redirect('sales:invoice_detail', pk=invoice.pk)

    if request.method == 'POST':
        form = ReturnForm(
            request.POST, lines=lines, user=user,
            initial={'date': sales_return.date if sales_return else timezone.localdate()},
        )
        if form.is_valid():
            with transaction.atomic():
                if sales_return is None:
                    sales_return = SalesReturn(invoice=invoice, created_by=user)
                sales_return.date = form.cleaned_data['date']
                sales_return.note = form.cleaned_data['note']
                sales_return.save()
                sales_return.items.all().delete()
                for line in lines:
                    qty = form.cleaned_data.get(f"qty_{line['item'].pk}")
                    if qty:
                        SalesReturnItem.objects.create(
                            sales_return=sales_return,
                            invoice_item=line['item'], quantity=qty,
                        )

            if request.POST.get('action') == 'confirm':
                try:
                    sales_return.confirm(user)
                    messages.success(
                        request,
                        f'تم حفظ واعتماد المرتجع {sales_return.reference}، '
                        'ورجعت البضاعة للمخزن.',
                    )
                except ValidationError as e:
                    messages.error(
                        request,
                        ' '.join(e.messages) + ' (تم حفظ المرتجع كمسودة)',
                    )
            else:
                messages.success(request, 'تم حفظ المرتجع كمسودة.')
            return redirect('sales:return_detail', pk=sales_return.pk)
    else:
        initial = {
            'date': sales_return.date if sales_return else timezone.localdate(),
            'note': sales_return.note if sales_return else '',
        }
        if sales_return:
            for ri in sales_return.items.all():
                initial[f'qty_{ri.invoice_item_id}'] = ri.quantity
        form = ReturnForm(initial=initial, lines=lines, user=user)

    context = {
        'form': form,
        'invoice': invoice,
        'sales_return': sales_return,
        'rows': _build_rows(form, lines),
        'rate': fmt(invoice.exchange_rate),
        'data': {'rate': str(invoice.exchange_rate or 0)},
    }
    return render(request, 'sales/return_form.html', context)


# ------------------------------------------------------------
# التفاصيل والإجراءات
# ------------------------------------------------------------
@login_required
def return_detail(request, pk):
    sales_return = get_object_or_404(scoped_returns(request.user), pk=pk)
    rate = sales_return.invoice.exchange_rate

    rows = []
    items = sales_return.items.select_related('invoice_item__product')
    for number, item in enumerate(items, start=1):
        unit = item.invoice_item.unit_price_usd or ZERO
        line = item.line_refund_usd
        rows.append({
            'n': number,
            'name': item.invoice_item.product.name,
            'code': item.invoice_item.product.code,
            'qty': fmt(item.quantity),
            'unit_usd': fmt(unit),
            'line_usd': fmt(line),
            'line_sdg': (
                fmt((line * rate).quantize(CENT, ROUND_HALF_UP)) if rate else '-'
            ),
        })

    context = {
        'sr': sales_return,
        'rows': rows,
        'rate': fmt(rate),
        'total_usd': fmt(sales_return.refund_usd),
        'total_sdg': fmt(sales_return.refund_sdg),
        'is_draft': sales_return.status == SalesReturn.Status.DRAFT,
    }
    return render(request, 'sales/return_detail.html', context)


@login_required
@require_POST
def return_confirm(request, pk):
    sales_return = get_object_or_404(scoped_returns(request.user), pk=pk)
    try:
        sales_return.confirm(request.user)
        messages.success(
            request,
            f'تم اعتماد المرتجع {sales_return.reference}، ورجعت البضاعة للمخزن.',
        )
    except ValidationError as e:
        messages.error(request, ' '.join(e.messages))
    return redirect('sales:return_detail', pk=pk)


@login_required
@require_POST
def return_cancel(request, pk):
    sales_return = get_object_or_404(scoped_returns(request.user), pk=pk)
    try:
        sales_return.cancel(request.user)
        messages.success(request, f'تم إلغاء المرتجع {sales_return.reference}.')
    except ValidationError as e:
        messages.error(request, ' '.join(e.messages))
    return redirect('sales:return_detail', pk=pk)