from datetime import date
from decimal import Decimal
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import get_user_warehouses
from catalog.models import Category, Product

from .forms import TransferForm, transfer_formset_class
from .models import StockMovement, StockTransfer

ZERO = Decimal('0')


def fmt(value):
    if value is None:
        return '-'
    return f'{value:,.2f}'


def parse_day(value):
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def owns(user, warehouse_id):
    return get_user_warehouses(user).filter(pk=warehouse_id).exists()


def scoped_transfers(user):
    """التحويلات التي مخزن المستخدم طرف فيها (المدير: الكل)"""
    mine = get_user_warehouses(user)
    return (
        StockTransfer.objects
        .filter(Q(from_warehouse__in=mine) | Q(to_warehouse__in=mine))
        .select_related(
            'from_warehouse__branch', 'to_warehouse__branch',
            'created_by', 'sent_by', 'received_by',
        )
        .distinct()
    )


def keep_params(request):
    params = request.GET.copy()
    params.pop('page', None)
    return params.urlencode()


# ============================================================
# أرصدة المخازن
# ============================================================
@login_required
def stock_list(request):
    user = request.user
    mine = get_user_warehouses(user).select_related('branch')
    qs = StockMovement.objects.filter(warehouse__in=mine)

    wid = request.GET.get('warehouse', '')
    if wid.isdigit() and mine.filter(pk=int(wid)).exists():
        qs = qs.filter(warehouse_id=int(wid))
    else:
        wid = ''

    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(
            Q(product__name__icontains=q) | Q(product__code__icontains=q)
        )

    cat = request.GET.get('category', '')
    if cat.isdigit():
        qs = qs.filter(product__category_id=int(cat))
    else:
        cat = ''

    show_zero = request.GET.get('zero') == '1'

    data = (
        qs.values(
            'warehouse_id', 'warehouse__name', 'warehouse__branch__name',
            'product_id', 'product__code', 'product__name',
            'product__unit', 'product__cost_usd',
        )
        .annotate(qty=Sum('quantity'))
        .order_by(
            'warehouse__branch__name', 'warehouse__name', 'product__name',
        )
    )
    if not show_zero:
        data = data.exclude(qty=0)

    items_count = 0
    total_value = ZERO
    for d in data:
        items_count += 1
        total_value += d['qty'] * d['product__cost_usd']

    page_obj = Paginator(data, 50).get_page(request.GET.get('page'))
    rows = []
    for d in page_obj:
        value = d['qty'] * d['product__cost_usd']
        rows.append({
            'wid': d['warehouse_id'],
            'pid': d['product_id'],
            'wh': f"{d['warehouse__branch__name']} - {d['warehouse__name']}",
            'code': d['product__code'],
            'name': d['product__name'],
            'unit': d['product__unit'],
            'qty': fmt(d['qty']),
            'negative': d['qty'] < 0,
            'cost': fmt(d['product__cost_usd']),
            'value': fmt(value),
        })

    context = {
        'rows': rows,
        'page_obj': page_obj,
        'query': keep_params(request),
        'warehouses': mine,
        'categories': Category.objects.all(),
        'is_manager': user.is_superuser,
        'f_wid': wid,
        'f_q': q,
        'f_category': cat,
        'f_zero': show_zero,
        'items_count': items_count,
        'total_value': fmt(total_value),
    }
    return render(request, 'inventory/stock_list.html', context)


# ============================================================
# سجل الحركات
# ============================================================
@login_required
def movement_list(request):
    user = request.user
    mine = get_user_warehouses(user).select_related('branch')
    qs = (
        StockMovement.objects
        .filter(warehouse__in=mine)
        .select_related('product', 'warehouse__branch', 'created_by')
    )

    wid = request.GET.get('warehouse', '')
    if wid.isdigit() and mine.filter(pk=int(wid)).exists():
        qs = qs.filter(warehouse_id=int(wid))
    else:
        wid = ''

    mtype = request.GET.get('type', '')
    if mtype in StockMovement.MovementType.values:
        qs = qs.filter(movement_type=mtype)
    else:
        mtype = ''

    product = None
    pid = request.GET.get('product', '')
    if pid.isdigit():
        product = Product.objects.filter(pk=int(pid)).first()
    if product:
        qs = qs.filter(product=product)
    else:
        pid = ''

    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(
            Q(product__name__icontains=q) | Q(product__code__icontains=q)
            | Q(reference__icontains=q)
        )

    d_from = parse_day(request.GET.get('from', ''))
    d_to = parse_day(request.GET.get('to', ''))
    if d_from:
        qs = qs.filter(date__date__gte=d_from)
    if d_to:
        qs = qs.filter(date__date__lte=d_to)

    page_obj = Paginator(qs, 30).get_page(request.GET.get('page'))
    rows = [
        {'m': m, 'qty': fmt(m.quantity), 'negative': m.quantity < 0}
        for m in page_obj
    ]

    clear_params = request.GET.copy()
    clear_params.pop('product', None)
    clear_params.pop('page', None)

    context = {
        'rows': rows,
        'page_obj': page_obj,
        'query': keep_params(request),
        'warehouses': mine,
        'types': StockMovement.MovementType.choices,
        'product': product,
        'clear_product_query': clear_params.urlencode(),
        'f_wid': wid,
        'f_type': mtype,
        'f_pid': pid,
        'f_q': q,
        'f_from': d_from.isoformat() if d_from else '',
        'f_to': d_to.isoformat() if d_to else '',
    }
    return render(request, 'inventory/movement_list.html', context)


# ============================================================
# التحويلات: القائمة
# ============================================================
@login_required
def transfer_list(request):
    user = request.user
    is_manager = user.is_superuser
    mine_ids = set(get_user_warehouses(user).values_list('pk', flat=True))
    qs = scoped_transfers(user).prefetch_related('items__product')

    status = request.GET.get('status', '')
    if status in StockTransfer.Status.values:
        qs = qs.filter(status=status)
    else:
        status = ''

    direction = request.GET.get('direction', '')
    if not is_manager and direction == 'out':
        qs = qs.filter(from_warehouse_id__in=mine_ids)
    elif not is_manager and direction == 'in':
        qs = qs.filter(to_warehouse_id__in=mine_ids)
    else:
        direction = ''

    loan = request.GET.get('loan', '')
    if loan == 'open':
        qs = qs.filter(
            is_loan=True, loan_returned=False,
            status__in=[
                StockTransfer.Status.SENT, StockTransfer.Status.RECEIVED,
            ],
        )
    elif loan == 'all':
        qs = qs.filter(is_loan=True)
    else:
        loan = ''

    q = request.GET.get('q', '').strip()
    if q:
        cond = Q(note__icontains=q)
        code = q.upper().removeprefix('TR-')
        if code.isdigit():
            cond |= Q(pk=int(code))
        qs = qs.filter(cond)

    d_from = parse_day(request.GET.get('from', ''))
    d_to = parse_day(request.GET.get('to', ''))
    if d_from:
        qs = qs.filter(created_at__date__gte=d_from)
    if d_to:
        qs = qs.filter(created_at__date__lte=d_to)

    page_obj = Paginator(qs, 20).get_page(request.GET.get('page'))
    rows = []
    for t in page_obj:
        items = list(t.items.all())
        parts = [f'{i.product.name} × {i.quantity:,.2f}' for i in items[:3]]
        summary = '، '.join(parts)
        if len(items) > 3:
            summary += f' (+{len(items) - 3})'

        is_from = t.from_warehouse_id in mine_ids
        is_to = t.to_warehouse_id in mine_ids
        if is_manager:
            side = ''
        elif is_from and is_to:
            side = 'بين مخازنك'
        elif is_from:
            side = 'صادر'
        else:
            side = 'وارد'
        rows.append({'t': t, 'summary': summary, 'side': side})

    context = {
        'rows': rows,
        'page_obj': page_obj,
        'query': keep_params(request),
        'statuses': StockTransfer.Status.choices,
        'is_manager': is_manager,
        'f_status': status,
        'f_direction': direction,
        'f_loan': loan,
        'f_q': q,
        'f_from': d_from.isoformat() if d_from else '',
        'f_to': d_to.isoformat() if d_to else '',
    }
    return render(request, 'inventory/transfer_list.html', context)


# ============================================================
# التحويلات: إنشاء / تعديل مسودة
# ============================================================
@login_required
def transfer_form(request, pk=None):
    user = request.user
    mine = get_user_warehouses(user).filter(is_active=True)
    if not mine.exists():
        messages.error(request, 'حسابك غير مربوط بمخزن. تواصل مع المدير.')
        return redirect('web:dashboard')

    transfer = None
    if pk is not None:
        transfer = get_object_or_404(scoped_transfers(user), pk=pk)
        if not owns(user, transfer.from_warehouse_id):
            raise PermissionDenied
        if transfer.status != StockTransfer.Status.DRAFT:
            messages.error(request, 'لا يمكن تعديل تحويل غير مسودة.')
            return redirect('inventory:transfer_detail', pk=pk)

    FormSet = transfer_formset_class()

    if request.method == 'POST':
        form = TransferForm(request.POST, instance=transfer, user=user)
        formset = FormSet(request.POST, instance=transfer)
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                saved = form.save(commit=False)
                if saved.pk is None:
                    saved.created_by = user
                saved.save()
                formset.instance = saved
                formset.save()

            if request.POST.get('action') == 'send':
                try:
                    saved.send(user)
                    messages.success(
                        request,
                        f'تم حفظ وإرسال التحويل {saved.reference}. '
                        'البضاعة الآن في الطريق.',
                    )
                except ValidationError as e:
                    messages.error(
                        request,
                        ' '.join(e.messages) + ' (تم حفظ التحويل كمسودة)',
                    )
            else:
                messages.success(request, 'تم حفظ التحويل كمسودة.')
            return redirect('inventory:transfer_detail', pk=saved.pk)
    else:
        initial = {}
        if transfer is None:
            frm = request.GET.get('from', '')
            to = request.GET.get('to', '')
            if frm.isdigit() and mine.filter(pk=int(frm)).exists():
                initial['from_warehouse'] = int(frm)
            if to.isdigit():
                initial['to_warehouse'] = int(to)
            note = request.GET.get('note', '')[:200]
            if note:
                initial['note'] = note
        form = TransferForm(instance=transfer, user=user, initial=initial)
        formset = FormSet(instance=transfer)

    products = {
        str(p.pk): p.name for p in Product.objects.filter(is_active=True)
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

    context = {
        'form': form,
        'formset': formset,
        'transfer': transfer,
        'data': {'products': products, 'stock': stock},
    }
    return render(request, 'inventory/transfer_form.html', context)


# ============================================================
# التحويلات: التفاصيل والإجراءات
# ============================================================
@login_required
def transfer_detail(request, pk):
    user = request.user
    transfer = get_object_or_404(scoped_transfers(user), pk=pk)
    st = StockTransfer.Status

    from_side = owns(user, transfer.from_warehouse_id)
    to_side = owns(user, transfer.to_warehouse_id)
    is_draft = transfer.status == st.DRAFT

    rows = []
    any_short = False
    for number, item in enumerate(
        transfer.items.select_related('product'), start=1,
    ):
        row = {
            'n': number,
            'name': item.product.name,
            'code': item.product.code,
            'unit': item.product.unit,
            'qty': fmt(item.quantity),
        }
        if is_draft:
            available = StockMovement.balance(
                item.product, transfer.from_warehouse,
            )
            row['available'] = fmt(available)
            row['short'] = available < item.quantity
            any_short = any_short or row['short']
        rows.append(row)

    loan_open = (
        transfer.is_loan and not transfer.loan_returned
        and transfer.status == st.RECEIVED
    )
    return_url = ''
    if transfer.is_loan and transfer.status in (st.SENT, st.RECEIVED) and to_side:
        return_url = '?' + urlencode({
            'from': transfer.to_warehouse_id,
            'to': transfer.from_warehouse_id,
            'note': f'إرجاع استلاف {transfer.reference}',
        })

    context = {
        't': transfer,
        'rows': rows,
        'is_draft': is_draft,
        'any_short': any_short,
        'can_edit': is_draft and from_side,
        'can_receive': transfer.status == st.SENT and to_side,
        'can_cancel_sent': transfer.status == st.SENT and from_side,
        'can_mark_returned': loan_open and from_side,
        'return_url': return_url,
        'loan_open': loan_open,
    }
    return render(request, 'inventory/transfer_detail.html', context)


def _act(request, pk, side, method_name, ok_message, allowed_status=None):
    """تنفيذ إجراء على تحويل بعد التحقق من الطرف المسموح"""
    user = request.user
    transfer = get_object_or_404(scoped_transfers(user), pk=pk)
    warehouse_id = (
        transfer.from_warehouse_id if side == 'from' else transfer.to_warehouse_id
    )
    if not owns(user, warehouse_id):
        raise PermissionDenied
    try:
        getattr(transfer, method_name)(user)
        messages.success(request, f'{transfer.reference}: {ok_message}')
    except ValidationError as e:
        messages.error(request, ' '.join(e.messages))
    return redirect('inventory:transfer_detail', pk=pk)


@login_required
@require_POST
def transfer_send(request, pk):
    return _act(
        request, pk, 'from', 'send',
        'تم الإرسال، والبضاعة الآن في الطريق.',
    )


@login_required
@require_POST
def transfer_receive(request, pk):
    return _act(
        request, pk, 'to', 'receive',
        'تم تأكيد الاستلام وأضيفت البضاعة لمخزنك.',
    )


@login_required
@require_POST
def transfer_cancel(request, pk):
    return _act(request, pk, 'from', 'cancel', 'تم الإلغاء.')


@login_required
@require_POST
def transfer_loan_returned(request, pk):
    user = request.user
    transfer = get_object_or_404(scoped_transfers(user), pk=pk)
    if not owns(user, transfer.from_warehouse_id):
        raise PermissionDenied
    if (
        not transfer.is_loan or transfer.loan_returned
        or transfer.status != StockTransfer.Status.RECEIVED
    ):
        messages.error(request, 'لا ينطبق هذا الإجراء على هذا التحويل.')
    else:
        transfer.loan_returned = True
        transfer.save(update_fields=['loan_returned'])
        messages.success(
            request, f'{transfer.reference}: تم تسجيل إرجاع الاستلاف.',
        )
    return redirect('inventory:transfer_detail', pk=pk)