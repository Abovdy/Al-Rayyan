from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.models import Branch, ExchangeRate

from .forms import ExpenseForm
from .models import Expense, ExpenseCategory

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


def user_branch(user):
    profile = getattr(user, 'profile', None)
    return profile.branch if profile else None


def scoped_expenses(user):
    """منصرفات فرع المستخدم فقط (المدير: الكل)"""
    qs = Expense.objects.select_related('category', 'branch', 'created_by')
    if user.is_superuser:
        return qs
    branch = user_branch(user)
    return qs.filter(branch=branch) if branch else qs.none()


# ------------------------------------------------------------
# القائمة
# ------------------------------------------------------------
@login_required
def expense_list(request):
    user = request.user
    qs = scoped_expenses(user)

    status = request.GET.get('status', '')
    if status not in Expense.Status.values:
        status = ''
    q = request.GET.get('q', '').strip()
    category = request.GET.get('category', '')
    branch_id = request.GET.get('branch', '')
    d_from = parse_day(request.GET.get('from', ''))
    d_to = parse_day(request.GET.get('to', ''))

    if status:
        qs = qs.filter(status=status)
    if q:
        cond = Q(description__icontains=q)
        code = q.upper().removeprefix('EX-')
        if code.isdigit():
            cond |= Q(pk=int(code))
        qs = qs.filter(cond)
    if category.isdigit():
        qs = qs.filter(category_id=int(category))
    else:
        category = ''
    if user.is_superuser and branch_id.isdigit():
        qs = qs.filter(branch_id=int(branch_id))
    else:
        branch_id = ''
    if d_from:
        qs = qs.filter(date__gte=d_from)
    if d_to:
        qs = qs.filter(date__lte=d_to)

    # الإجماليات: المنصرفات السارية فقط ضمن الفلترة الحالية
    total_usd = total_sdg = ZERO
    count = 0
    for expense in qs.filter(status=Expense.Status.ACTIVE):
        count += 1
        total_usd += expense.amount_usd or ZERO
        total_sdg += expense.amount_sdg or ZERO

    params = request.GET.copy()
    params.pop('page', None)
    page_obj = Paginator(qs, 20).get_page(request.GET.get('page'))
    rows = [
        {
            'e': e,
            'amount': fmt(e.amount),
            'usd': fmt(e.amount_usd),
            'sdg': fmt(e.amount_sdg),
        }
        for e in page_obj
    ]

    context = {
        'rows': rows,
        'page_obj': page_obj,
        'query': params.urlencode(),
        'statuses': Expense.Status.choices,
        'categories': ExpenseCategory.objects.all(),
        'branches': Branch.objects.all(),
        'is_manager': user.is_superuser,
        'f_status': status,
        'f_q': q,
        'f_category': category,
        'f_branch': branch_id,
        'f_from': d_from.isoformat() if d_from else '',
        'f_to': d_to.isoformat() if d_to else '',
        'sum_count': count,
        'sum_usd': fmt(total_usd),
        'sum_sdg': fmt(total_sdg),
    }
    return render(request, 'finance/expense_list.html', context)


# ------------------------------------------------------------
# إضافة منصرف
# ------------------------------------------------------------
@login_required
def expense_new(request):
    user = request.user
    branch = user_branch(user)
    if not user.is_superuser and branch is None:
        messages.error(request, 'حسابك غير مربوط بفرع. تواصل مع المدير.')
        return redirect('web:dashboard')

    rate = ExchangeRate.current()

    if request.method == 'POST':
        form = ExpenseForm(request.POST, user=user)
        if form.is_valid():
            expense = form.save(commit=False)
            if not user.is_superuser:
                expense.branch = branch
            expense.created_by = user
            expense.save()
            messages.success(request, f'تم تسجيل المنصرف {expense.reference}.')
            if request.POST.get('action') == 'another':
                return redirect('finance:expense_new')
            return redirect('finance:expense_detail', pk=expense.pk)
    else:
        form = ExpenseForm(user=user, initial={'date': timezone.localdate()})

    context = {
        'form': form,
        'rate': rate,
        'is_manager': user.is_superuser,
        'branch_name': branch.name if branch else '',
        'has_categories': ExpenseCategory.objects.exists(),
        'data': {'rate': str(rate.rate) if rate else '0'},
    }
    return render(request, 'finance/expense_form.html', context)


# ------------------------------------------------------------
# التفاصيل والإلغاء
# ------------------------------------------------------------
@login_required
def expense_detail(request, pk):
    expense = get_object_or_404(scoped_expenses(request.user), pk=pk)
    context = {
        'e': expense,
        'amount': fmt(expense.amount),
        'usd': fmt(expense.amount_usd),
        'sdg': fmt(expense.amount_sdg),
        'rate': fmt(expense.exchange_rate),
        'can_cancel': (
            request.user.is_superuser
            and expense.status == Expense.Status.ACTIVE
        ),
    }
    return render(request, 'finance/expense_detail.html', context)


@login_required
@require_POST
def expense_cancel(request, pk):
    if not request.user.is_superuser:
        raise PermissionDenied
    expense = get_object_or_404(scoped_expenses(request.user), pk=pk)
    try:
        expense.cancel(request.user)
        messages.success(request, f'تم إلغاء المنصرف {expense.reference}.')
    except ValidationError as e:
        messages.error(request, ' '.join(e.messages))
    return redirect('finance:expense_detail', pk=pk)