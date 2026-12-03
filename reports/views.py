from collections import defaultdict
from datetime import date
from decimal import Decimal
from functools import wraps

from django.contrib import admin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from core.models import Branch, Warehouse
from finance.models import Expense
from inventory.models import StockMovement, StockTransfer
from sales.models import SalesInvoice, SalesReturn

from .pdf import build_pdf

ZERO = Decimal('0')


def fmt(value):
    if value is None:
        return '-'
    return f'{value:,.2f}'


def manager_only(view):
    """التقارير للمدير فقط"""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not request.user.is_superuser:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def get_period(request):
    """الفترة من ?from=...&to=... (الافتراضي: من أول الشهر لليوم)"""
    today = timezone.localdate()

    def parse(name, default):
        try:
            return date.fromisoformat(request.GET.get(name, ''))
        except ValueError:
            return default

    d_from = parse('from', today.replace(day=1))
    d_to = parse('to', today)
    if d_from > d_to:
        d_from, d_to = d_to, d_from
    return d_from, d_to


def wants_pdf(request):
    return request.GET.get('format') == 'pdf'


def pdf_link(request):
    params = request.GET.copy()
    params['format'] = 'pdf'
    return '?' + params.urlencode()


def pdf_response(filename, title, subtitle, sections, landscape_mode=False):
    content = build_pdf(title, subtitle, sections, landscape_mode)
    response = HttpResponse(content, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{filename}"'
    return response


def page(request, template, title, context):
    ctx = {**admin.site.each_context(request), 'title': title}
    ctx.update(context)
    ctx['pdf_url'] = pdf_link(request) if template != 'reports/index.html' else None
    return render(request, template, ctx)


# ------------------------------------------------------------
@manager_only
def index(request):
    return page(request, 'reports/index.html', 'التقارير', {})


# ------------------------------------------------------------
# 1) المبيعات والأرباح
# ------------------------------------------------------------
def _new_row():
    return {
        'invoices': 0,
        'sales_usd': ZERO, 'sales_sdg': ZERO,
        'returns_usd': ZERO, 'returns_sdg': ZERO,
        'cost_usd': ZERO, 'returned_cost_usd': ZERO,
        'exp_usd': ZERO,
    }


def _summarize(name, r):
    net_usd = r['sales_usd'] - r['returns_usd']
    net_sdg = r['sales_sdg'] - r['returns_sdg']
    cogs = r['cost_usd'] - r['returned_cost_usd']
    gross = net_usd - cogs
    net_profit = gross - r['exp_usd']
    return {
        'branch': name,
        'invoices': r['invoices'],
        'sales_usd': fmt(r['sales_usd']),
        'sales_sdg': fmt(r['sales_sdg']),
        'returns_usd': fmt(r['returns_usd']),
        'returns_sdg': fmt(r['returns_sdg']),
        'net_usd': fmt(net_usd),
        'net_sdg': fmt(net_sdg),
        'cogs': fmt(cogs),
        'gross': fmt(gross),
        'exp': fmt(r['exp_usd']),
        'net_profit': fmt(net_profit),
        'loss': net_profit < 0,
    }


@manager_only
def sales_profit(request):
    d_from, d_to = get_period(request)
    rows = defaultdict(_new_row)
    for branch in Branch.objects.all():
        rows[branch.name]  # عشان تظهر كل الفروع حتى لو ما فيها حركة

    invoices = (
        SalesInvoice.objects
        .filter(status=SalesInvoice.Status.CONFIRMED,
                date__range=(d_from, d_to))
        .select_related('warehouse__branch')
        .prefetch_related('items')
    )
    for inv in invoices:
        row = rows[inv.warehouse.branch.name]
        rate = inv.exchange_rate or ZERO
        row['invoices'] += 1
        for item in inv.items.all():
            revenue = item.quantity * (item.unit_price_usd or ZERO)
            row['sales_usd'] += revenue
            row['sales_sdg'] += revenue * rate
            row['cost_usd'] += item.quantity * (item.unit_cost_usd or ZERO)

    returns = (
        SalesReturn.objects
        .filter(status=SalesReturn.Status.CONFIRMED,
                date__range=(d_from, d_to))
        .select_related('invoice__warehouse__branch')
        .prefetch_related('items__invoice_item')
    )
    for ret in returns:
        row = rows[ret.invoice.warehouse.branch.name]
        rate = ret.invoice.exchange_rate or ZERO
        for item in ret.items.all():
            original = item.invoice_item
            refund = item.quantity * (original.unit_price_usd or ZERO)
            row['returns_usd'] += refund
            row['returns_sdg'] += refund * rate
            row['returned_cost_usd'] += (
                item.quantity * (original.unit_cost_usd or ZERO)
            )

    expenses = (
        Expense.objects
        .filter(status=Expense.Status.ACTIVE, date__range=(d_from, d_to))
        .select_related('branch')
    )
    for exp in expenses:
        rows[exp.branch.name]['exp_usd'] += exp.amount_usd or ZERO

    total = _new_row()
    for r in rows.values():
        for key in total:
            total[key] += r[key]

    table = [_summarize(name, r) for name, r in sorted(rows.items())]
    total_row = _summarize('الإجمالي', total)

    if wants_pdf(request):
        keys = [
            'branch', 'invoices', 'sales_usd', 'sales_sdg', 'returns_usd',
            'returns_sdg', 'net_usd', 'net_sdg', 'cogs', 'gross', 'exp',
            'net_profit',
        ]
        headers = [
            'الفرع', 'عدد الفواتير', 'المبيعات $', 'المبيعات بالجنيه',
            'المرتجعات $', 'المرتجعات بالجنيه', 'صافي المبيعات $',
            'صافي المبيعات بالجنيه', 'تكلفة البضاعة المباعة $',
            'مجمل الربح $', 'المنصرفات $', 'صافي الربح $',
        ]
        section = {
            'headers': headers,
            'rows': [[r[k] for k in keys] for r in table],
            'footer': [total_row[k] for k in keys],
            'weights': [1.4] + [1] * 11,
            'note': (
                'مبالغ الجنيه محسوبة بسعر الصرف المثبت في كل فاتورة. '
                'الأرباح بالدولار لأن التكلفة بالدولار. '
                'صافي الربح = صافي المبيعات - تكلفة البضاعة المباعة - المنصرفات.'
            ),
        }
        return pdf_response(
            f'sales_report_{d_from}_{d_to}.pdf',
            'تقرير المبيعات والأرباح', f'الفترة: من {d_from} إلى {d_to}',
            [section], landscape_mode=True,
        )

    context = {
        'd_from': d_from, 'd_to': d_to,
        'rows': table, 'total': total_row,
    }
    return page(request, 'reports/sales_profit.html',
                'تقرير المبيعات والأرباح', context)


# ------------------------------------------------------------
# 2) أرصدة المخازن
# ------------------------------------------------------------
@manager_only
def stock_report(request):
    wid = request.GET.get('warehouse', '')
    selected = int(wid) if wid.isdigit() else None

    qs = StockMovement.objects.all()
    if selected:
        qs = qs.filter(warehouse_id=selected)

    data = (
        qs.values(
            'warehouse__branch__name', 'warehouse__name',
            'product__code', 'product__name', 'product__cost_usd',
        )
        .annotate(qty=Sum('quantity'))
        .exclude(qty=0)
        .order_by(
            'warehouse__branch__name', 'warehouse__name', 'product__name',
        )
    )

    groups = {}
    grand = ZERO
    for d in data:
        title = f"{d['warehouse__branch__name']} - {d['warehouse__name']}"
        group = groups.setdefault(
            title, {'title': title, 'rows': [], 'total_raw': ZERO},
        )
        value = d['qty'] * d['product__cost_usd']
        group['total_raw'] += value
        grand += value
        group['rows'].append({
            'code': d['product__code'],
            'name': d['product__name'],
            'qty': fmt(d['qty']),
            'cost': fmt(d['product__cost_usd']),
            'value': fmt(value),
            'negative': d['qty'] < 0,
        })
    for group in groups.values():
        group['total'] = fmt(group['total_raw'])

    transit = []
    sent = (
        StockTransfer.objects
        .filter(status=StockTransfer.Status.SENT)
        .select_related('from_warehouse__branch', 'to_warehouse__branch')
        .prefetch_related('items__product')
    )
    for t in sent:
        for item in t.items.all():
            transit.append({
                'reference': t.reference,
                'product': item.product.name,
                'qty': fmt(item.quantity),
                'from': str(t.from_warehouse),
                'to': str(t.to_warehouse),
            })

    if wants_pdf(request):
        sections = []
        for g in groups.values():
            sections.append({
                'heading': g['title'],
                'headers': ['الكود', 'المنتج', 'الرصيد', 'التكلفة $', 'القيمة $'],
                'rows': [
                    [r['code'], r['name'], r['qty'], r['cost'], r['value']]
                    for r in g['rows']
                ],
                'footer': ['إجمالي قيمة المخزن', '', '', '', g['total']],
                'weights': [1.2, 3, 1, 1, 1.2],
            })
        if groups:
            sections.append({'heading': f'إجمالي قيمة المخزون: {fmt(grand)} $'})
        else:
            sections.append({'note': 'لا توجد أرصدة.'})
        sections.append({
            'heading': 'بضاعة في الطريق (تحويلات مرسلة ولم تستلم)',
            'headers': ['التحويل', 'المنتج', 'الكمية', 'من', 'إلى'],
            'rows': [
                [t['reference'], t['product'], t['qty'], t['from'], t['to']]
                for t in transit
            ],
            'weights': [1, 3, 1, 2, 2],
            'note': None if transit else 'لا توجد بضاعة في الطريق.',
        })
        return pdf_response(
            f'stock_report_{timezone.localdate()}.pdf',
            'تقرير أرصدة المخازن', f'بتاريخ {timezone.localdate()}',
            sections,
        )

    context = {
        'groups': list(groups.values()),
        'grand_total': fmt(grand),
        'transit': transit,
        'warehouses': Warehouse.objects.select_related('branch'),
        'selected': selected,
    }
    return page(request, 'reports/stock.html', 'تقرير أرصدة المخازن', context)


# ------------------------------------------------------------
# 3) المنصرفات
# ------------------------------------------------------------
@manager_only
def expenses_report(request):
    d_from, d_to = get_period(request)
    groups = defaultdict(lambda: {'count': 0, 'usd': ZERO, 'sdg': ZERO})
    total = {'count': 0, 'usd': ZERO, 'sdg': ZERO}

    expenses = (
        Expense.objects
        .filter(status=Expense.Status.ACTIVE, date__range=(d_from, d_to))
        .select_related('branch', 'category')
    )
    for exp in expenses:
        usd = exp.amount_usd or ZERO
        sdg = exp.amount_sdg or ZERO
        for g in (groups[(exp.branch.name, exp.category.name)], total):
            g['count'] += 1
            g['usd'] += usd
            g['sdg'] += sdg

    rows = [
        {
            'branch': branch, 'category': category,
            'count': g['count'], 'usd': fmt(g['usd']), 'sdg': fmt(g['sdg']),
        }
        for (branch, category), g in sorted(groups.items())
    ]
    total_row = {
        'count': total['count'],
        'usd': fmt(total['usd']), 'sdg': fmt(total['sdg']),
    }

    if wants_pdf(request):
        section = {
            'headers': ['الفرع', 'التصنيف', 'العدد', 'الإجمالي $', 'الإجمالي بالجنيه'],
            'rows': [
                [r['branch'], r['category'], r['count'], r['usd'], r['sdg']]
                for r in rows
            ],
            'footer': [
                'الإجمالي', '', total_row['count'],
                total_row['usd'], total_row['sdg'],
            ],
            'weights': [1.5, 1.5, 0.8, 1.2, 1.4],
            'note': 'المنصرفات الملغاة غير محسوبة. التحويل بين العملات بسعر الصرف المثبت وقت تسجيل كل منصرف.',
        }
        return pdf_response(
            f'expenses_report_{d_from}_{d_to}.pdf',
            'تقرير المنصرفات', f'الفترة: من {d_from} إلى {d_to}', [section],
        )

    context = {
        'd_from': d_from, 'd_to': d_to, 'rows': rows, 'total': total_row,
    }
    return page(request, 'reports/expenses.html',
                'تقرير المنصرفات', context)


# ------------------------------------------------------------
# 4) البضاعة المستلفة
# ------------------------------------------------------------
@manager_only
def loans_report(request):
    today = timezone.localdate()
    transfers = (
        StockTransfer.objects
        .filter(
            is_loan=True, loan_returned=False,
            status__in=[StockTransfer.Status.SENT,
                        StockTransfer.Status.RECEIVED],
        )
        .select_related('from_warehouse__branch', 'to_warehouse__branch')
        .prefetch_related('items__product')
        .order_by('created_at')
    )
    rows = []
    for t in transfers:
        start = timezone.localtime(t.sent_at or t.created_at).date()
        rows.append({
            'reference': t.reference,
            'status': t.get_status_display(),
            'from': str(t.from_warehouse),
            'to': str(t.to_warehouse),
            'date': start,
            'days': (today - start).days,
            'items': '، '.join(
                f'{i.product.name} × {i.quantity:,.2f}' for i in t.items.all()
            ),
            'url': reverse('inventory:transfer_detail', args=[t.pk]),        })

    if wants_pdf(request):
        section = {
            'headers': [
                'التحويل', 'الحالة', 'أعطى (المرسل)', 'استلف (المستلم)',
                'التاريخ', 'المدة (يوم)', 'البضاعة',
            ],
            'rows': [
                [r['reference'], r['status'], r['from'], r['to'],
                 str(r['date']), r['days'], r['items']]
                for r in rows
            ],
            'weights': [1, 1.2, 1.6, 1.6, 1.2, 0.9, 4],
            'note': None if rows else 'لا توجد بضاعة مستلفة غير مرجعة.',
        }
        return pdf_response(
            f'loans_report_{today}.pdf',
            'تقرير البضاعة المستلفة', f'بتاريخ {today}',
            [section], landscape_mode=True,
        )

    return page(request, 'reports/loans.html',
                'تقرير البضاعة المستلفة', {'rows': rows})