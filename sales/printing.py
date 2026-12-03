from decimal import Decimal, ROUND_HALF_UP

from django.http import HttpResponse

from reports.pdf import build_document_pdf
from web.models import CompanySettings

CENT = Decimal('0.01')

HEADERS = [
    '#', 'المنتج', 'الكمية', 'سعر الوحدة $', 'الإجمالي $',
    'سعر الوحدة بالجنيه', 'الإجمالي بالجنيه',
]
WEIGHTS = [0.5, 3.2, 0.9, 1.2, 1.2, 1.5, 1.5]


def money(value):
    if value is None:
        return '-'
    return f'{value:,.2f}'


def _user_name(user):
    if user is None:
        return '-'
    return user.get_full_name() or user.get_username()


def _branch_line(warehouse, company):
    branch = warehouse.branch
    parts = [branch.name]
    address = branch.address or company.address
    if address:
        parts.append(address)
    phone = branch.phone or company.phone
    if phone:
        parts.append(f'هاتف: {phone}')
    if company.commercial_register:
        parts.append(f'س.ت: {company.commercial_register}')
    return ' - '.join(parts)


def _item_rows(items, rate):
    rows = []
    for number, item in enumerate(items, start=1):
        unit_usd = item.effective_price_usd
        line_usd = item.line_total_usd
        unit_sdg = line_sdg = None
        if rate:
            unit_sdg = (unit_usd * rate).quantize(CENT, ROUND_HALF_UP)
            line_sdg = (line_usd * rate).quantize(CENT, ROUND_HALF_UP)
        rows.append([
            number, item.product.name, f'{item.quantity:,.2f}',
            money(unit_usd), money(line_usd), money(unit_sdg), money(line_sdg),
        ])
    return rows


def _pdf_response(filename, content):
    response = HttpResponse(content, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{filename}"'
    return response


def invoice_response(invoice):
    company = CompanySettings.load()
    items = list(invoice.items.select_related('product'))
    rate = invoice.effective_rate

    meta = [
        ('رقم الفاتورة', invoice.reference),
        ('التاريخ', str(invoice.date)),
        ('العميل', invoice.customer.name if invoice.customer else 'عميل نقدي'),
    ]
    if invoice.customer and invoice.customer.phone:
        meta.append(('هاتف العميل', invoice.customer.phone))
    meta += [
        ('المخزن', invoice.warehouse.name),
        ('الحالة', invoice.get_status_display()),
        ('سعر الصرف', f'{money(rate)} جنيه لكل دولار'),
        ('أنشأها', _user_name(invoice.created_by)),
    ]

    notes = []
    if invoice.status == invoice.Status.DRAFT:
        notes.append(
            'مسودة غير معتمدة: الأسعار وسعر الصرف قد تتغير عند الاعتماد.'
        )
    if invoice.note:
        notes.append(f'ملاحظة: {invoice.note}')
    if company.invoice_note:
        notes.append(company.invoice_note)

    totals = [
        ('الإجمالي بالدولار', money(invoice.total_usd)),
        ('سعر الصرف', money(rate)),
        ('الإجمالي بالجنيه', money(invoice.total_sdg)),
    ]
    content = build_document_pdf(
        company.name, _branch_line(invoice.warehouse, company), 'فاتورة بيع',
        meta, HEADERS, _item_rows(items, rate), totals,
        notes=notes, signatures=True, weights=WEIGHTS,
    )
    return _pdf_response(f'invoice_{invoice.pk}.pdf', content)


def quotation_response(quotation):
    company = CompanySettings.load()
    items = list(quotation.items.select_related('product'))
    rate = quotation.effective_rate

    meta = [
        ('رقم العرض', quotation.reference),
        ('التاريخ', str(quotation.date)),
        ('العميل', quotation.customer.name if quotation.customer else '-'),
    ]
    if quotation.customer and quotation.customer.phone:
        meta.append(('هاتف العميل', quotation.customer.phone))
    if quotation.valid_until:
        meta.append(('صالح لحدي', str(quotation.valid_until)))
    meta += [
        ('الحالة', quotation.get_status_display()),
        ('سعر الصرف', f'{money(rate)} جنيه لكل دولار'),
        ('أنشأه', _user_name(quotation.created_by)),
    ]

    notes = []
    if quotation.status == quotation.Status.DRAFT:
        notes.append(
            'مسودة غير صادرة: الأسعار وسعر الصرف قد تتغير عند الإصدار.'
        )
    else:
        notes.append('الأسعار بالجنيه محسوبة بسعر الصرف المثبت وقت إصدار العرض.')
    if quotation.note:
        notes.append(f'ملاحظة: {quotation.note}')
    if company.invoice_note:
        notes.append(company.invoice_note)

    totals = [
        ('الإجمالي بالدولار', money(quotation.total_usd)),
        ('سعر الصرف', money(rate)),
        ('الإجمالي بالجنيه', money(quotation.total_sdg)),
    ]
    content = build_document_pdf(
        company.name, _branch_line(quotation.warehouse, company), 'عرض سعر',
        meta, HEADERS, _item_rows(items, rate), totals,
        notes=notes, signatures=False, weights=WEIGHTS,
    )
    return _pdf_response(f'quotation_{quotation.pk}.pdf', content)