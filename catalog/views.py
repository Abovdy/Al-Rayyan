from decimal import Decimal, ROUND_HALF_UP

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import manager_required
from core.models import ExchangeRate
from inventory.models import StockMovement, StockTransferItem
from purchases.models import PurchaseItem
from sales.models import QuotationItem, SalesInvoiceItem

from .forms import CategoryForm, ProductForm
from .models import Category, Product

CENT = Decimal('0.01')

USAGE_MODELS = (
    StockMovement, StockTransferItem, SalesInvoiceItem, QuotationItem,
    PurchaseItem,
)


def fmt(value):
    if value is None:
        return '-'
    return f'{value:,.2f}'


def used_product_ids(ids):
    """المنتجات (من القائمة) اللي اتستخدمت في أي عملية"""
    used = set()
    for model in USAGE_MODELS:
        used.update(
            model.objects.filter(product_id__in=ids)
            .values_list('product_id', flat=True)
        )
    return used


# ------------------------------------------------------------
# قائمة المنتجات
# ------------------------------------------------------------
@login_required
def product_list(request):
    is_manager = request.user.is_superuser
    qs = Product.objects.select_related('category')

    status = request.GET.get('status', '')
    if not is_manager or status not in ('active', 'inactive', 'all'):
        status = 'active'
    if status == 'active':
        qs = qs.filter(is_active=True)
    elif status == 'inactive':
        qs = qs.filter(is_active=False)

    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(code__icontains=q))

    category = request.GET.get('category', '')
    if category.isdigit():
        qs = qs.filter(category_id=int(category))
    else:
        category = ''

    rate = ExchangeRate.current()
    rate_value = rate.rate if rate else None

    params = request.GET.copy()
    params.pop('page', None)
    page_obj = Paginator(qs.order_by('name'), 30).get_page(request.GET.get('page'))
    used = used_product_ids([p.pk for p in page_obj]) if is_manager else set()

    rows = []
    for p in page_obj:
        price = p.price_usd
        sdg = (
            (price * rate_value).quantize(CENT, ROUND_HALF_UP)
            if rate_value else None
        )
        if p.pricing_mode == Product.PricingMode.MARGIN:
            mode = f'هامش {(p.margin_percent or 0):,.2f}%'
        else:
            mode = 'سعر ثابت'
        rows.append({
            'p': p,
            'price_usd': fmt(price),
            'price_sdg': fmt(sdg),
            'cost': fmt(p.cost_usd),
            'mode': mode,
            'used': p.pk in used,
        })

    context = {
        'rows': rows,
        'page_obj': page_obj,
        'query': params.urlencode(),
        'categories': Category.objects.all(),
        'is_manager': is_manager,
        'rate': rate,
        'f_q': q,
        'f_category': category,
        'f_status': status,
    }
    return render(request, 'catalog/product_list.html', context)


# ------------------------------------------------------------
# إضافة / تعديل منتج (للمدير)
# ------------------------------------------------------------
@manager_required
def product_form(request, pk=None):
    product = get_object_or_404(Product, pk=pk) if pk else None

    if request.method == 'POST':
        form = ProductForm(request.POST, instance=product)
        if form.is_valid():
            with transaction.atomic():
                saved = form.save()
                if product is None:
                    qty = form.cleaned_data.get('opening_qty')
                    warehouse = form.cleaned_data.get('opening_warehouse')
                    if qty and warehouse:
                        StockMovement.objects.create(
                            product=saved, warehouse=warehouse,
                            movement_type=StockMovement.MovementType.OPENING,
                            quantity=qty, reference='رصيد افتتاحي',
                            created_by=request.user,
                        )
            if product is None:
                messages.success(request, f'تم إضافة المنتج «{saved.name}» ({saved.code}).')
                if request.POST.get('action') == 'another':
                    return redirect('catalog:product_new')
            else:
                messages.success(request, f'تم حفظ تعديلات المنتج «{saved.name}».')
            return redirect('catalog:product_list')
    else:
        form = ProductForm(instance=product)

    rate = ExchangeRate.current()
    context = {
        'form': form,
        'product': product,
        'rate': rate,
        'data': {'rate': str(rate.rate) if rate else '0'},
    }
    return render(request, 'catalog/product_form.html', context)


@manager_required
@require_POST
def product_toggle(request, pk):
    product = get_object_or_404(Product, pk=pk)
    product.is_active = not product.is_active
    product.save(update_fields=['is_active'])
    state = 'تم تفعيل' if product.is_active else 'تم إيقاف'
    messages.success(request, f'{state} المنتج «{product.name}».')
    return redirect(request.POST.get('next') or 'catalog:product_list')


@manager_required
@require_POST
def product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk)
    blocked = (
        'لا يمكن حذف «%s» لأنو مستخدم في فواتير أو حركات مخزون أو مشتريات. '
        'استخدم «إيقاف» بدلاً من الحذف.' % product.name
    )
    if used_product_ids([product.pk]):
        messages.error(request, blocked)
        return redirect('catalog:product_list')

    name = product.name
    try:
        product.delete()
    except ProtectedError:
        messages.error(request, blocked)
        return redirect('catalog:product_list')
    messages.success(request, f'تم حذف المنتج «{name}».')
    return redirect('catalog:product_list')


# ------------------------------------------------------------
# التصنيفات (للمدير)
# ------------------------------------------------------------
@manager_required
def category_list(request):
    if request.method == 'POST':
        form = CategoryForm(request.POST)
        if form.is_valid():
            category = form.save()
            messages.success(request, f'تم إضافة التصنيف «{category.name}».')
            return redirect('catalog:category_list')
    else:
        form = CategoryForm()

    categories = Category.objects.annotate(n=Count('product')).order_by('name')
    return render(request, 'catalog/category_list.html', {
        'form': form, 'categories': categories,
    })


@manager_required
@require_POST
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    if category.product_set.exists():
        messages.error(
            request, 'لا يمكن حذف تصنيف فيه منتجات. انقل المنتجات لتصنيف آخر أولاً.',
        )
    else:
        name = category.name
        category.delete()
        messages.success(request, f'تم حذف التصنيف «{name}».')
    return redirect('catalog:category_list')