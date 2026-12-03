from django.contrib import messages
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import manager_required
from accounts.models import UserProfile
from inventory.models import StockMovement, StockTransfer

from .forms_branches import BranchForm, WarehouseForm
from .models import Branch, Warehouse


def stock_item_counts():
    """عدد الأصناف اللي فيها رصيد لكل مخزن"""
    rows = (
        StockMovement.objects
        .values('warehouse_id', 'product_id')
        .annotate(q=Sum('quantity'))
        .exclude(q=0)
    )
    counts = {}
    for row in rows:
        counts[row['warehouse_id']] = counts.get(row['warehouse_id'], 0) + 1
    return counts


# ------------------------------------------------------------
# القائمة
# ------------------------------------------------------------
@manager_required
def branch_list(request):
    counts = stock_item_counts()
    data = []
    for branch in Branch.objects.prefetch_related('warehouses').order_by('name'):
        warehouses = [
            {'w': w, 'items': counts.get(w.pk, 0)}
            for w in sorted(branch.warehouses.all(), key=lambda w: w.name)
        ]
        data.append({'b': branch, 'whs': warehouses})
    return render(request, 'core/branch_list.html', {'data': data})


# ------------------------------------------------------------
# الفروع
# ------------------------------------------------------------
@manager_required
def branch_form(request, pk=None):
    branch = get_object_or_404(Branch, pk=pk) if pk else None

    if request.method == 'POST':
        form = BranchForm(request.POST, instance=branch)
        if form.is_valid():
            saved = form.save()
            if branch is None:
                messages.success(
                    request,
                    f'تم إضافة الفرع «{saved.name}». أضف ليهو مخزن من هنا.',
                )
            else:
                messages.success(request, f'تم حفظ بيانات الفرع «{saved.name}».')
            return redirect('core:branch_list')
    else:
        form = BranchForm(instance=branch)

    return render(request, 'core/branch_form.html', {
        'form': form, 'branch': branch,
    })


@manager_required
@require_POST
def branch_toggle(request, pk):
    branch = get_object_or_404(Branch, pk=pk)

    if branch.is_active:
        reasons = []
        if branch.warehouses.filter(is_active=True).exists():
            reasons.append('فيه مخازن نشطة (أوقفها أولاً)')
        if UserProfile.objects.filter(
            branch=branch, user__is_active=True, user__is_superuser=False,
        ).exists():
            reasons.append('فيه موظفين نشطين مربوطين بيه')
        if reasons:
            messages.error(
                request,
                f'لا يمكن إيقاف الفرع «{branch.name}»: ' + '، '.join(reasons) + '.',
            )
            return redirect('core:branch_list')

    branch.is_active = not branch.is_active
    branch.save(update_fields=['is_active'])
    state = 'تم تفعيل' if branch.is_active else 'تم إيقاف'
    messages.success(request, f'{state} الفرع «{branch.name}».')
    return redirect('core:branch_list')


# ------------------------------------------------------------
# المخازن
# ------------------------------------------------------------
@manager_required
def warehouse_form(request, branch_pk=None, pk=None):
    if pk is not None:
        warehouse = get_object_or_404(
            Warehouse.objects.select_related('branch'), pk=pk,
        )
        branch = warehouse.branch
    else:
        warehouse = None
        branch = get_object_or_404(Branch, pk=branch_pk)
        if not branch.is_active:
            messages.error(request, 'الفرع موقوف. فعّلو أولاً قبل إضافة مخزن.')
            return redirect('core:branch_list')

    if request.method == 'POST':
        form = WarehouseForm(request.POST, instance=warehouse, branch=branch)
        if form.is_valid():
            saved = form.save(commit=False)
            saved.branch = branch
            saved.save()
            if warehouse is None:
                messages.success(
                    request,
                    f'تم إضافة المخزن «{saved.name}» للفرع «{branch.name}». '
                    'اربطو بالموظفين من شاشة المستخدمين.',
                )
            else:
                messages.success(request, f'تم حفظ المخزن «{saved.name}».')
            return redirect('core:branch_list')
    else:
        form = WarehouseForm(instance=warehouse, branch=branch)

    return render(request, 'core/warehouse_form.html', {
        'form': form, 'warehouse': warehouse, 'branch': branch,
    })


@manager_required
@require_POST
def warehouse_toggle(request, pk):
    warehouse = get_object_or_404(
        Warehouse.objects.select_related('branch'), pk=pk,
    )

    if warehouse.is_active:
        reasons = []
        items = stock_item_counts().get(warehouse.pk, 0)
        if items:
            reasons.append(f'فيه رصيد لـ {items} صنف (حوّلو أو سوّيو أولاً)')
        if StockTransfer.objects.filter(
            status=StockTransfer.Status.SENT,
        ).filter(
            Q(from_warehouse=warehouse) | Q(to_warehouse=warehouse)
        ).exists():
            reasons.append('فيه تحويلات في الطريق')
        if reasons:
            messages.error(
                request,
                f'لا يمكن إيقاف المخزن «{warehouse.name}»: '
                + '، '.join(reasons) + '.',
            )
            return redirect('core:branch_list')
    elif not warehouse.branch.is_active:
        messages.error(request, 'الفرع موقوف. فعّل الفرع أولاً.')
        return redirect('core:branch_list')

    warehouse.is_active = not warehouse.is_active
    warehouse.save(update_fields=['is_active'])
    state = 'تم تفعيل' if warehouse.is_active else 'تم إيقاف'
    messages.success(request, f'{state} المخزن «{warehouse.name}».')
    return redirect('core:branch_list')