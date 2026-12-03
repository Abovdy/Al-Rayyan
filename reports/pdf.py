from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import arabic_reshaper
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

try:
    from bidi import get_display
except ImportError:  # نسخ قديمة من المكتبة
    from bidi.algorithm import get_display

FONT_NAME = 'AR'
_font_ready = False


def _find_font():
    """يبحث عن خط يدعم العربي: أولاً مجلد reports/fonts ثم خطوط النظام"""
    fonts_dir = Path(__file__).resolve().parent / 'fonts'
    candidates = sorted(fonts_dir.glob('*.ttf')) if fonts_dir.exists() else []
    candidates += [Path(p) for p in (
        r'C:\Windows\Fonts\arial.ttf',
        r'C:\Windows\Fonts\tahoma.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    )]
    for path in candidates:
        if path.exists():
            return path
    raise RuntimeError(
        'لم يتم العثور على خط عربي. ضع ملف خط (.ttf) داخل المجلد reports/fonts'
    )


def _ensure_font():
    global _font_ready
    if not _font_ready:
        pdfmetrics.registerFont(TTFont(FONT_NAME, str(_find_font())))
        _font_ready = True


def shape(text):
    """تشبيك الحروف العربية وترتيبها للعرض من اليمين لليسار"""
    return get_display(arabic_reshaper.reshape(str(text)), base_dir='R')


def _wrap_lines(text, size, max_width):
    """تقسيم النص لأسطر حسب العرض المتاح (قبل التشبيك)"""
    words = str(text).split()
    lines, current = [], ''
    for word in words:
        trial = f'{current} {word}'.strip()
        if not current or stringWidth(shape(trial), FONT_NAME, size) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _para(text, style, width):
    lines = _wrap_lines(text, style.fontSize, width)
    html = '<br/>'.join(escape(shape(line)) for line in lines)
    return Paragraph(html or '&nbsp;', style)


# ------------------------------------------------------------
# التقارير (جداول)
# ------------------------------------------------------------
def build_pdf(title, subtitle, sections, landscape_mode=False):
    """
    sections: قائمة من القواميس، كل قاموس فيه (كلها اختيارية):
      heading: عنوان القسم
      headers: عناوين الأعمدة      rows: الصفوف (قائمة قوائم)
      footer: صف الإجمالي          weights: أوزان عرض الأعمدة
      note: ملاحظة تحت الجدول
    ترتيب الأعمدة المنطقي: العمود الأول يظهر في أقصى اليمين.
    """
    _ensure_font()
    pagesize = landscape(A4) if landscape_mode else A4
    margin = 10 * mm
    avail = pagesize[0] - 2 * margin

    title_style = ParagraphStyle(
        'title', fontName=FONT_NAME, fontSize=15, leading=20,
        alignment=TA_CENTER,
    )
    sub_style = ParagraphStyle(
        'sub', fontName=FONT_NAME, fontSize=9, leading=13,
        alignment=TA_CENTER, textColor=colors.grey,
    )
    heading_style = ParagraphStyle(
        'heading', fontName=FONT_NAME, fontSize=11, leading=15,
        alignment=TA_RIGHT,
    )
    note_style = ParagraphStyle(
        'note', fontName=FONT_NAME, fontSize=8, leading=12,
        alignment=TA_RIGHT, textColor=colors.grey,
    )

    story = [_para(title, title_style, avail)]
    if subtitle:
        story.append(_para(subtitle, sub_style, avail))
    story.append(Spacer(1, 4 * mm))

    for number, sec in enumerate(sections):
        if sec.get('heading'):
            story.append(_para(sec['heading'], heading_style, avail))
            story.append(Spacer(1, 2 * mm))

        headers = sec.get('headers')
        rows = sec.get('rows') or []
        note = sec.get('note')

        if headers and rows:
            ncols = len(headers)
            size = 7 if ncols >= 10 else 9
            cell_style = ParagraphStyle(
                f'cell{number}', fontName=FONT_NAME, fontSize=size,
                leading=size + 3, alignment=TA_CENTER,
            )
            weights = sec.get('weights') or [1] * ncols
            total_weight = sum(weights)
            widths = [avail * w / total_weight for w in weights]
            order = list(range(ncols))[::-1]  # عكس الأعمدة لتبدأ من اليمين

            def make_line(values):
                values = list(values) + [''] * (ncols - len(values))
                return [_para(values[i], cell_style, widths[i] - 6) for i in order]

            data = [make_line(headers)] + [make_line(r) for r in rows]
            footer = sec.get('footer')
            if footer:
                data.append(make_line(footer))

            table = Table(
                data, colWidths=[widths[i] for i in order], repeatRows=1,
            )
            style = [
                ('GRID', (0, 0), (-1, -1), 0.4, colors.grey),
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e6e6e6')),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('LEFTPADDING', (0, 0), (-1, -1), 3),
                ('RIGHTPADDING', (0, 0), (-1, -1), 3),
                ('TOPPADDING', (0, 0), (-1, -1), 3),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ]
            if footer:
                style.append(
                    ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#f2f2f2'))
                )
            table.setStyle(TableStyle(style))
            story.append(table)
        elif headers and not note:
            story.append(_para('لا توجد بيانات.', note_style, avail))

        if note:
            story.append(Spacer(1, 2 * mm))
            story.append(_para(note, note_style, avail))
        story.append(Spacer(1, 5 * mm))

    stamp = timezone.localtime().strftime('%Y-%m-%d %H:%M')

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont(FONT_NAME, 8)
        canvas.setFillColor(colors.grey)
        width = pagesize[0]
        canvas.drawString(margin, 8 * mm, shape(f'طبع في {stamp}'))
        canvas.drawCentredString(width / 2, 8 * mm, shape(f'صفحة {doc.page}'))
        canvas.drawRightString(width - margin, 8 * mm, shape('الريان سستم'))
        canvas.restoreState()

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=pagesize,
        leftMargin=margin, rightMargin=margin,
        topMargin=margin, bottomMargin=15 * mm,
    )
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buffer.getvalue()


# ------------------------------------------------------------
# المستندات (فاتورة / عرض سعر)
# ------------------------------------------------------------
def build_document_pdf(company, branch_line, title, meta, headers, rows,
                       totals, notes=None, signatures=True, weights=None):
    """
    مستند من صفحة واحدة (فاتورة أو عرض سعر):
      company/branch_line: ترويسة الشركة والفرع
      meta: قائمة أزواج (عنوان، قيمة) تظهر في مربع البيانات
      headers/rows/weights: جدول البنود (العمود الأول يظهر في أقصى اليمين)
      totals: قائمة أزواج (عنوان، قيمة) تظهر على اليسار تحت الجدول
    """
    _ensure_font()
    pagesize = A4
    margin = 12 * mm
    avail = pagesize[0] - 2 * margin

    def style(name, size, leading, align, color=colors.black):
        return ParagraphStyle(
            name, fontName=FONT_NAME, fontSize=size, leading=leading,
            alignment=align, textColor=color,
        )

    company_style = style('doc_company', 18, 24, TA_CENTER)
    sub_style = style('doc_sub', 9, 13, TA_CENTER, colors.grey)
    title_style = style('doc_title', 14, 19, TA_CENTER)
    text_style = style('doc_text', 9, 13, TA_RIGHT)
    cell_style = style('doc_cell', 9, 12, TA_CENTER)
    note_style = style('doc_note', 8, 12, TA_RIGHT, colors.grey)

    story = [_para(company, company_style, avail)]
    if branch_line:
        story.append(_para(branch_line, sub_style, avail))
    story.append(Spacer(1, 2 * mm))
    story.append(HRFlowable(width='100%', thickness=0.8, color=colors.grey))
    story.append(Spacer(1, 2 * mm))
    story.append(_para(title, title_style, avail))
    story.append(Spacer(1, 3 * mm))

    # ---- مربع البيانات (زوجين في كل صف) ----
    pairs = list(meta)
    if len(pairs) % 2:
        pairs.append(('', ''))
    meta_rows = []
    for i in range(0, len(pairs), 2):
        (l1, v1), (l2, v2) = pairs[i], pairs[i + 1]
        meta_rows.append([l1, v1, l2, v2])
    meta_weights = [0.9, 2.1, 0.9, 2.1]
    meta_widths = [avail * w / sum(meta_weights) for w in meta_weights]
    meta_order = [3, 2, 1, 0]  # العنوان الأول في أقصى اليمين
    meta_data = [
        [_para(row[i], text_style, meta_widths[i] - 6) for i in meta_order]
        for row in meta_rows
    ]
    meta_table = Table(
        meta_data, colWidths=[meta_widths[i] for i in meta_order],
    )
    meta_table.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.4, colors.grey),
        ('INNERGRID', (0, 0), (-1, -1), 0.25, colors.lightgrey),
        ('BACKGROUND', (1, 0), (1, -1), colors.HexColor('#f2f2f2')),
        ('BACKGROUND', (3, 0), (3, -1), colors.HexColor('#f2f2f2')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    story.append(meta_table)
    story.append(Spacer(1, 4 * mm))

    # ---- جدول البنود ----
    ncols = len(headers)
    weights = weights or [1] * ncols
    widths = [avail * w / sum(weights) for w in weights]
    order = list(range(ncols))[::-1]

    def make_line(values):
        values = list(values) + [''] * (ncols - len(values))
        return [_para(values[i], cell_style, widths[i] - 6) for i in order]

    items_data = [make_line(headers)] + [make_line(r) for r in rows]
    items_table = Table(
        items_data, colWidths=[widths[i] for i in order], repeatRows=1,
    )
    items_table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.4, colors.grey),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e6e6e6')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    story.append(items_table)
    story.append(Spacer(1, 4 * mm))

    # ---- الإجماليات (على اليسار) ----
    totals_width = avail * 0.5
    totals_widths = [totals_width * 0.45, totals_width * 0.55]  # [القيمة، العنوان]
    totals_data = [
        [_para(value, cell_style, totals_widths[0] - 6),
         _para(label, text_style, totals_widths[1] - 6)]
        for label, value in totals
    ]
    totals_table = Table(totals_data, colWidths=totals_widths, hAlign='LEFT')
    totals_table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.4, colors.grey),
        ('BACKGROUND', (1, 0), (1, -1), colors.HexColor('#f2f2f2')),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#e6e6e6')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    story.append(totals_table)

    # ---- الملاحظات ----
    for note in (notes or []):
        story.append(Spacer(1, 2 * mm))
        story.append(_para(note, note_style, avail))

    # ---- التوقيعات ----
    if signatures:
        story.append(Spacer(1, 14 * mm))
        half = avail / 2
        sig_table = Table(
            [[_para('توقيع العميل', text_style, half - 6),
              _para('توقيع البائع', text_style, half - 6)]],
            colWidths=[half, half], rowHeights=[22 * mm],
        )
        sig_table.setStyle(TableStyle([
            ('BOX', (0, 0), (-1, -1), 0.4, colors.grey),
            ('INNERGRID', (0, 0), (-1, -1), 0.4, colors.grey),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]))
        story.append(sig_table)

    stamp = timezone.localtime().strftime('%Y-%m-%d %H:%M')

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont(FONT_NAME, 8)
        canvas.setFillColor(colors.grey)
        canvas.drawString(margin, 8 * mm, shape(f'طبع في {stamp}'))
        canvas.drawCentredString(
            pagesize[0] / 2, 8 * mm, shape(f'صفحة {doc.page}'),
        )
        canvas.drawRightString(
            pagesize[0] - margin, 8 * mm, shape('الريان سستم'),
        )
        canvas.restoreState()

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=pagesize,
        leftMargin=margin, rightMargin=margin,
        topMargin=margin, bottomMargin=15 * mm,
    )
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buffer.getvalue()