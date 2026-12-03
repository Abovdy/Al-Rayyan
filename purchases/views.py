from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import manager_required
from catalog.models import Product
from core.models import ExchangeRate, Warehouse

from .forms import PurchaseForm, SupplierForm, purchase_formset_class
from .models import Purchase, Supplier

ZERO = Decimal('0')


def fmt(value, places=2):
    if value is None:
        return '-'
    return f'{value:,.{places}f}'


def parse_day(value):
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def current_rate():
    current = ExchangeRate.current()
    return current.rate if current else None


# ============================================================
# الموردين
# ============================================================
@manager_required
def supplier_list(request):
    qs = Supplier.objects.all()

    status = request.GET.get('status', '')
    if status not in ('active', 'inactive', 'all'):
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
    purchases = (
        Purchase.objects
        .filter(
            supplier_id__in=[s.pk for s in page_obj],
            status=Purchase.Status.CONFIRMED,
        )
        .prefetch_related('items')
    )
    for p in purchases:
        counts[p.supplier_id] = counts.get(p.supplier_id, 0) + 1
        totals[p.supplier_id] = totals.get(p.supplier_id, ZERO) + p.total_usd

    rows = [
        {
            's': s,
            'count': counts.get(s.pk, 0),
            'total': fmt(totals.get(s.pk, ZERO)),
        }
        for s in page_obj
    ]
    return render(request, 'purchases/supplier_list.html', {
        'rows': rows, 'page_obj': page_obj, 'query': params.urlencode(),
        'f_q': q, 'f_status': status,
    })


@manager_required
def supplier_form(request, pk=None):
    supplier = get_object_or_404(Supplier, pk=pk) if pk else None
    if request.method == 'POST':
        form = SupplierForm(request.POST, instance=supplier)
        if form.is_valid():
            saved = form.save()
            if supplier is None:
                messages.success(request, f'تم إضافة المورد «{saved.name}».')
            else:
                messages.success(request, f'تم حفظ بيانات المورد «{saved.name}».')
            return redirect('purchases:supplier_list')
    else:
        form = SupplierForm(
            instance=supplier, initial={} if supplier else {'is_active': True},
        )
    return render(request, 'purchases/supplier_form.html', {
        'form': form, 'supplier': supplier,
    })


@manager_required
@require_POST
def supplier_toggle(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    supplier.is_active = not supplier.is_active
    supplier.save(update_fields=['is_active'])
    state = 'تم تفعيل' if supplier.is_active else 'تم إيقاف'
    messages.success(request, f'{state} المورد «{supplier.name}».')
    return redirect(request.POST.get('next') or 'purchases:supplier_list')


# ============================================================
# فواتير الشراء: القائمة
# ============================================================
@manager_required
def purchase_list(request):
    qs = (
        Purchase.objects
        .select_related('supplier', 'warehouse__branch')
        .prefetch_related('items')
    )

    status = request.GET.get('status', '')
    if status in Purchase.Status.values:
        qs = qs.filter(status=status)
    else:
        status = ''

    supplier = request.GET.get('supplier', '')
    if supplier.isdigit():
        qs = qs.filter(supplier_id=int(supplier))
    else:
        supplier = ''

    warehouse = request.GET.get('warehouse', '')
    if warehouse.isdigit():
        qs = qs.filter(warehouse_id=int(warehouse))
    else:
        warehouse = ''

    currency = request.GET.get('currency', '')
    if currency in Purchase.Currency.values:
        qs = qs.filter(currency=currency)
    else:
        currency = ''

    q = request.GET.get('q', '').strip()
    if q:
        cond = Q(supplier__name__icontains=q) | Q(supplier_invoice_no__icontains=q)
        code = q.upper().removeprefix('PU-')
        if code.isdigit():
            cond |= Q(pk=int(code))
        qs = qs.filter(cond)

    d_from = parse_day(request.GET.get('from', ''))
    d_to = parse_day(request.GET.get('to', ''))
    if d_from:
        qs = qs.filter(date__gte=d_from)
    if d_to:
        qs = qs.filter(date__lte=d_to)

    confirmed = list(qs.filter(status=Purchase.Status.CONFIRMED))
    sum_usd = sum((p.total_usd for p in confirmed), ZERO)

    params = request.GET.copy()
    params.pop('page', None)
    page_obj = Paginator(qs, 20).get_page(request.GET.get('page'))
    rows = [
        {
            'p': p,
            'total': fmt(p.total),
            'usd': fmt(p.total_usd) if p.status == Purchase.Status.CONFIRMED else '-',
        }
        for p in page_obj
    ]

    return render(request, 'purchases/purchase_list.html', {
        'rows': rows,
        'page_obj': page_obj,
        'query': params.urlencode(),
        'statuses': Purchase.Status.choices,
        'currencies': Purchase.Currency.choices,
        'suppliers': Supplier.objects.order_by('name'),
        'warehouses': Warehouse.objects.select_related('branch'),
        'f_status': status,
        'f_supplier': supplier,
        'f_warehouse': warehouse,
        'f_currency': currency,
        'f_q': q,
        'f_from': d_from.isoformat() if d_from else '',
        'f_to': d_to.isoformat() if d_to else '',
        'sum_count': len(confirmed),
        'sum_usd': fmt(sum_usd),
    })


# ============================================================
# فواتير الشراء: إنشاء / تعديل مسودة
# ============================================================
@manager_required
def purchase_form(request, pk=None):
    purchase = None
    if pk is not None:
        purchase = get_object_or_404(Purchase, pk=pk)
        if purchase.status != Purchase.Status.DRAFT:
            messages.error(request, 'لا يمكن تعديل فاتورة غير مسودة.')
            return redirect('purchases:purchase_detail', pk=pk)

    FormSet = purchase_formset_class()

    if request.method == 'POST':
        form = PurchaseForm(request.POST, instance=purchase)
        formset = FormSet(request.POST, instance=purchase)
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                saved = form.save(commit=False)
                if saved.pk is None:
                    saved.created_by = request.user
                saved.save()
                formset.instance = saved
                formset.save()

            if request.POST.get('action') == 'confirm':
                try:
                    saved.confirm(request.user)
                    messages.success(
                        request,
                        f'تم حفظ واعتماد الفاتورة {saved.reference}، '
                        'ودخلت البضاعة المخزن وتحدثت تكلفة المنتجات.',
                    )
                except ValidationError as e:
                    messages.error(
                        request,
                        ' '.join(e.messages) + ' (تم حفظ الفاتورة كمسودة)',
                    )
            else:
                messages.success(request, 'تم حفظ الفاتورة كمسودة.')
            return redirect('purchases:purchase_detail', pk=saved.pk)
    else:
        form = PurchaseForm(
            instance=purchase,
            initial={} if purchase else {'currency': Purchase.Currency.USD},
        )
        formset = FormSet(instance=purchase)

    rate = current_rate()
    products = {
        str(p.pk): {'name': p.name, 'cost': str(p.cost_usd)}
        for p in Product.objects.filter(is_active=True)
    }
    return render(request, 'purchases/purchase_form.html', {
        'form': form,
        'formset': formset,
        'purchase': purchase,
        'rate': rate,
        'data': {'products': products, 'rate': str(rate) if rate else '0'},
    })


# ============================================================
# فواتير الشراء: التفاصيل والإجراءات
# ============================================================
@manager_required
def purchase_detail(request, pk):
    purchase = get_object_or_404(
        Purchase.objects.select_related(
            'supplier', 'warehouse__branch', 'created_by', 'confirmed_by',
        ),
        pk=pk,
    )
    is_draft = purchase.status == Purchase.Status.DRAFT
    is_usd = purchase.currency == Purchase.Currency.USD
    rate = purchase.exchange_rate or current_rate()

    def estimate(value):
        """مقابل القيمة بالدولار قبل الاعتماد"""
        if is_usd:
            return value
        return (value / rate) if rate else None

    rows = []
    est_total = ZERO
    for number, item in enumerate(
        purchase.items.select_related('product'), start=1,
    ):
        line = item.quantity * item.unit_price
        if item.unit_cost_usd is not None:
            unit_usd = item.unit_cost_usd
            line_usd = item.quantity * item.unit_cost_usd
        else:
            unit_usd = estimate(item.unit_price)
            line_usd = estimate(line)
        if line_usd is not None:
            est_total += line_usd
        rows.append({
            'n': number,
            'name': item.product.name,
            'code': item.product.code,
            'unit': item.product.unit,
            'qty': fmt(item.quantity),
            'price': fmt(item.unit_price),
            'line': fmt(line),
            'unit_usd': fmt(unit_usd, 4) if unit_usd is not None else '-',
            'line_usd': fmt(line_usd),
        })

    confirmed = purchase.status == Purchase.Status.CONFIRMED
    return render(request, 'purchases/purchase_detail.html', {
        'p': purchase,
        'rows': rows,
        'is_draft': is_draft,
        'is_confirmed': confirmed,
        'rate': fmt(rate),
        'rate_final': purchase.exchange_rate is not None,
        'total': fmt(purchase.total),
        'total_usd': fmt(purchase.total_usd if confirmed else est_total),
    })


@manager_required
@require_POST
def purchase_confirm(request, pk):
    purchase = get_object_or_404(Purchase, pk=pk)
    try:
        purchase.confirm(request.user)
        messages.success(
            request,
            f'تم اعتماد الفاتورة {purchase.reference}، ودخلت البضاعة المخزن '
            'وتحدثت تكلفة المنتجات.',
        )
    except ValidationError as e:
        messages.error(request, ' '.join(e.messages))
    return redirect('purchases:purchase_detail', pk=pk)


@manager_required
@require_POST
def purchase_cancel(request, pk):
    purchase = get_object_or_404(Purchase, pk=pk)
    try:
        purchase.cancel(request.user)
        messages.success(request, f'تم إلغاء الفاتورة {purchase.reference}.')
    except ValidationError as e:
        messages.error(request, ' '.join(e.messages))
    return redirect('purchases:purchase_detail', pk=pk)