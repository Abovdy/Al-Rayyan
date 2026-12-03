from datetime import date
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
from catalog.models import Product
from core.models import ExchangeRate
from inventory.models import StockMovement

from .forms import (
    InvoiceForm, QuotationForm, item_formset_class, quotation_formset_class,
)
from .models import Quotation, SalesInvoice
from .printing import invoice_response, quotation_response

ZERO = Decimal('0')
CENT = Decimal('0.01')


def fmt(value):
    if value is None:
        return '-'
    return f'{value:,.2f}'


def parse_day(value):
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def scoped_invoices(user):
    """فواتير مخازن المستخدم فقط (المدير: الكل)"""
    return (
        SalesInvoice.objects
        .filter(warehouse__in=get_user_warehouses(user))
        .select_related('customer', 'warehouse__branch', 'created_by')
    )


def scoped_quotations(user):
    return (
        Quotation.objects
        .filter(warehouse__in=get_user_warehouses(user))
        .select_related(
            'customer', 'warehouse__branch', 'created_by', 'invoice',
        )
    )


def _form_context(user, form, formset):
    """بيانات مشتركة لشاشتي الفاتورة وعرض السعر"""
    rate = ExchangeRate.current()

    products = {
        str(p.pk): {'name': p.name, 'usd': str(p.price_usd)}
        for p in Product.objects.filter(is_active=True)
    }
    stock = {}
    movements = (
        StockMovement.objects
        .filter(warehouse__in=get_user_warehouses(user))
        .values('warehouse_id', 'product_id')
        .annotate(qty=Sum('quantity'))
    )
    for m in movements:
        stock.setdefault(str(m['warehouse_id']), {})[str(m['product_id'])] = str(m['qty'])

    return {
        'form': form,
        'formset': formset,
        'rate': rate,
        'is_manager': user.is_superuser,
        'data': {
            'products': products,
            'stock': stock,
            'rate': str(rate.rate) if rate else None,
        },
    }


def _filters(request, qs, prefix):
    """فلترة القوائم: الحالة والبحث والتاريخ"""
    status = request.GET.get('status', '')
    q = request.GET.get('q', '').strip()
    d_from = parse_day(request.GET.get('from', ''))
    d_to = parse_day(request.GET.get('to', ''))

    if status:
        qs = qs.filter(status=status)
    if q:
        cond = Q(customer__name__icontains=q)
        code = q.upper().removeprefix(prefix)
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


def _detail_rows(items, rate):
    rows, cost = [], ZERO
    for number, item in enumerate(items, start=1):
        unit = item.effective_price_usd
        line = item.line_total_usd
        rows.append({
            'n': number,
            'code': item.product.code,
            'name': item.product.name,
            'qty': fmt(item.quantity),
            'unit_usd': fmt(unit),
            'line_usd': fmt(line),
            'unit_sdg': fmt((unit * rate).quantize(CENT, ROUND_HALF_UP)) if rate else '-',
            'line_sdg': fmt((line * rate).quantize(CENT, ROUND_HALF_UP)) if rate else '-',
        })
        cost += item.quantity * (getattr(item, 'unit_cost_usd', None) or ZERO)
    return rows, cost


# ============================================================
# فواتير البيع
# ============================================================
@login_required
def invoice_list(request):
    qs = scoped_invoices(request.user).prefetch_related('items__product')
    status = request.GET.get('status', '')
    if status not in SalesInvoice.Status.values:
        request.GET = request.GET.copy()
        request.GET['status'] = ''
    page_obj, ctx = _filters(request, qs, 'SI-')

    rows = [
        {'inv': inv, 'usd': fmt(inv.total_usd), 'sdg': fmt(inv.total_sdg)}
        for inv in page_obj
    ]
    context = {
        'rows': rows, 'page_obj': page_obj,
        'statuses': SalesInvoice.Status.choices, **ctx,
    }
    return render(request, 'sales/invoice_list.html', context)


@login_required
def invoice_form(request, pk=None):
    user = request.user
    if not get_user_warehouses(user).filter(is_active=True).exists():
        messages.error(request, 'حسابك غير مربوط بمخزن. تواصل مع المدير.')
        return redirect('web:dashboard')

    invoice = None
    if pk is not None:
        invoice = get_object_or_404(scoped_invoices(user), pk=pk)
        if invoice.status != SalesInvoice.Status.DRAFT:
            messages.error(request, 'لا يمكن تعديل فاتورة غير مسودة.')
            return redirect('sales:invoice_detail', pk=pk)

    FormSet = item_formset_class(user)

    if request.method == 'POST':
        form = InvoiceForm(request.POST, instance=invoice, user=user)
        formset = FormSet(request.POST, instance=invoice)
        if form.is_valid() and formset.is_valid():
            live = [
                f for f in formset.forms
                if f.cleaned_data and not f.cleaned_data.get('DELETE')
            ]
            if not live:
                messages.error(request, 'أضف منتجاً واحداً على الأقل.')
            else:
                with transaction.atomic():
                    saved = form.save(commit=False)
                    if saved.pk is None:
                        saved.created_by = user
                    saved.save()
                    formset.instance = saved
                    formset.save()

                if request.POST.get('action') == 'confirm':
                    try:
                        saved.confirm(user)
                        messages.success(
                            request, f'تم حفظ واعتماد الفاتورة {saved.reference}.',
                        )
                    except ValidationError as e:
                        messages.error(
                            request,
                            ' '.join(e.messages) + ' (تم حفظ الفاتورة كمسودة)',
                        )
                else:
                    messages.success(request, 'تم حفظ الفاتورة كمسودة.')
                return redirect('sales:invoice_detail', pk=saved.pk)
    else:
        form = InvoiceForm(instance=invoice, user=user)
        formset = FormSet(instance=invoice)

    context = {**_form_context(user, form, formset), 'invoice': invoice}
    return render(request, 'sales/invoice_form.html', context)


@login_required
def invoice_detail(request, pk):
    invoice = get_object_or_404(scoped_invoices(request.user), pk=pk)
    items = list(invoice.items.select_related('product'))
    rate = invoice.effective_rate
    rows, cost = _detail_rows(items, rate)

    show_profit = (
        request.user.is_superuser
        and invoice.status == SalesInvoice.Status.CONFIRMED
    )
    context = {
        'invoice': invoice,
        'rows': rows,
        'rate': fmt(rate),
        'total_usd': fmt(invoice.total_usd),
        'total_sdg': fmt(invoice.total_sdg),
        'is_draft': invoice.status == SalesInvoice.Status.DRAFT,
        'show_profit': show_profit,
        'cost_usd': fmt(cost),
        'profit_usd': fmt(invoice.total_usd - cost),
    }
    return render(request, 'sales/invoice_detail.html', context)


@login_required
@require_POST
def invoice_confirm(request, pk):
    invoice = get_object_or_404(scoped_invoices(request.user), pk=pk)
    try:
        invoice.confirm(request.user)
        messages.success(request, f'تم اعتماد الفاتورة {invoice.reference}.')
    except ValidationError as e:
        messages.error(request, ' '.join(e.messages))
    return redirect('sales:invoice_detail', pk=pk)


@login_required
@require_POST
def invoice_cancel(request, pk):
    invoice = get_object_or_404(scoped_invoices(request.user), pk=pk)
    try:
        invoice.cancel(request.user)
        messages.success(request, f'تم إلغاء الفاتورة {invoice.reference}.')
    except ValidationError as e:
        messages.error(request, ' '.join(e.messages))
    return redirect('sales:invoice_detail', pk=pk)


@login_required
def invoice_pdf(request, pk):
    invoice = get_object_or_404(scoped_invoices(request.user), pk=pk)
    return invoice_response(invoice)


# ============================================================
# عروض الأسعار
# ============================================================
@login_required
def quotation_list(request):
    qs = scoped_quotations(request.user).prefetch_related('items__product')
    status = request.GET.get('status', '')
    if status not in Quotation.Status.values:
        request.GET = request.GET.copy()
        request.GET['status'] = ''
    page_obj, ctx = _filters(request, qs, 'QT-')

    today = timezone.localdate()
    rows = [
        {
            'q': q,
            'usd': fmt(q.total_usd),
            'sdg': fmt(q.total_sdg),
            'expired': (
                q.status == Quotation.Status.ISSUED
                and q.valid_until is not None and q.valid_until < today
            ),
        }
        for q in page_obj
    ]
    context = {
        'rows': rows, 'page_obj': page_obj,
        'statuses': Quotation.Status.choices, **ctx,
    }
    return render(request, 'sales/quotation_list.html', context)


@login_required
def quotation_form(request, pk=None):
    user = request.user
    if not get_user_warehouses(user).filter(is_active=True).exists():
        messages.error(request, 'حسابك غير مربوط بمخزن. تواصل مع المدير.')
        return redirect('web:dashboard')

    quotation = None
    if pk is not None:
        quotation = get_object_or_404(scoped_quotations(user), pk=pk)
        if quotation.status != Quotation.Status.DRAFT:
            messages.error(request, 'لا يمكن تعديل عرض غير مسودة.')
            return redirect('sales:quotation_detail', pk=pk)

    FormSet = quotation_formset_class(user)

    if request.method == 'POST':
        form = QuotationForm(request.POST, instance=quotation, user=user)
        formset = FormSet(request.POST, instance=quotation)
        if form.is_valid() and formset.is_valid():
            live = [
                f for f in formset.forms
                if f.cleaned_data and not f.cleaned_data.get('DELETE')
            ]
            if not live:
                messages.error(request, 'أضف منتجاً واحداً على الأقل.')
            else:
                with transaction.atomic():
                    saved = form.save(commit=False)
                    if saved.pk is None:
                        saved.created_by = user
                    saved.save()
                    formset.instance = saved
                    formset.save()

                if request.POST.get('action') == 'issue':
                    try:
                        saved.issue(user)
                        messages.success(
                            request, f'تم حفظ وإصدار العرض {saved.reference}.',
                        )
                    except ValidationError as e:
                        messages.error(
                            request,
                            ' '.join(e.messages) + ' (تم حفظ العرض كمسودة)',
                        )
                else:
                    messages.success(request, 'تم حفظ العرض كمسودة.')
                return redirect('sales:quotation_detail', pk=saved.pk)
    else:
        form = QuotationForm(instance=quotation, user=user)
        formset = FormSet(instance=quotation)

    context = {**_form_context(user, form, formset), 'quotation': quotation}
    return render(request, 'sales/quotation_form.html', context)


@login_required
def quotation_detail(request, pk):
    quotation = get_object_or_404(scoped_quotations(request.user), pk=pk)
    items = list(quotation.items.select_related('product'))
    rate = quotation.effective_rate
    rows, _ = _detail_rows(items, rate)

    today = timezone.localdate()
    expired = (
        quotation.valid_until is not None and quotation.valid_until < today
    )
    context = {
        'quotation': quotation,
        'rows': rows,
        'rate': fmt(rate),
        'total_usd': fmt(quotation.total_usd),
        'total_sdg': fmt(quotation.total_sdg),
        'is_draft': quotation.status == Quotation.Status.DRAFT,
        'is_issued': quotation.status == Quotation.Status.ISSUED,
        'expired': expired,
    }
    return render(request, 'sales/quotation_detail.html', context)


@login_required
@require_POST
def quotation_issue(request, pk):
    quotation = get_object_or_404(scoped_quotations(request.user), pk=pk)
    try:
        quotation.issue(request.user)
        messages.success(request, f'تم إصدار العرض {quotation.reference}.')
    except ValidationError as e:
        messages.error(request, ' '.join(e.messages))
    return redirect('sales:quotation_detail', pk=pk)


@login_required
@require_POST
def quotation_convert(request, pk):
    quotation = get_object_or_404(scoped_quotations(request.user), pk=pk)
    try:
        invoice = quotation.convert_to_invoice(request.user)
    except ValidationError as e:
        messages.error(request, ' '.join(e.messages))
        return redirect('sales:quotation_detail', pk=pk)
    messages.success(
        request,
        f'تم تحويل العرض {quotation.reference} إلى فاتورة مسودة {invoice.reference}. '
        'راجعها ثم اعتمدها.',
    )
    return redirect('sales:invoice_detail', pk=invoice.pk)


@login_required
@require_POST
def quotation_cancel(request, pk):
    quotation = get_object_or_404(scoped_quotations(request.user), pk=pk)
    try:
        quotation.cancel(request.user)
        messages.success(request, f'تم إلغاء العرض {quotation.reference}.')
    except ValidationError as e:
        messages.error(request, ' '.join(e.messages))
    return redirect('sales:quotation_detail', pk=pk)


@login_required
def quotation_pdf(request, pk):
    quotation = get_object_or_404(scoped_quotations(request.user), pk=pk)
    return quotation_response(quotation)