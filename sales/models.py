from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import Sum
from django.utils import timezone

from catalog.models import Product
from core.models import ExchangeRate, Warehouse
from inventory.models import StockMovement

CENT = Decimal('0.01')


class Customer(models.Model):
    name = models.CharField('اسم العميل', max_length=150)
    phone = models.CharField('الهاتف', max_length=30, blank=True)
    address = models.CharField('العنوان', max_length=200, blank=True)
    is_active = models.BooleanField('نشط', default=True)

    class Meta:
        verbose_name = 'عميل'
        verbose_name_plural = 'العملاء'
        ordering = ['name']

    def __str__(self):
        return self.name


# ------------------------------------------------------------
# فواتير البيع
# ------------------------------------------------------------
class SalesInvoice(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', 'مسودة'
        CONFIRMED = 'confirmed', 'معتمدة'
        CANCELLED = 'cancelled', 'ملغاة'

    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT,
        null=True, blank=True, verbose_name='العميل',
        help_text='اتركه فارغاً للبيع النقدي لعميل غير مسجل.',
    )
    warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, verbose_name='المخزن',
    )
    date = models.DateField('التاريخ', default=timezone.localdate)
    exchange_rate = models.DecimalField(
        'سعر الصرف المثبت', max_digits=12, decimal_places=2,
        null=True, blank=True, editable=False,
    )
    status = models.CharField(
        'الحالة', max_length=10,
        choices=Status.choices, default=Status.DRAFT,
    )
    note = models.CharField('ملاحظة', max_length=200, blank=True)

    created_at = models.DateTimeField('تاريخ الإنشاء', auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, editable=False,
        related_name='+', verbose_name='أنشأها',
    )
    confirmed_at = models.DateTimeField('تاريخ الاعتماد', null=True, blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, editable=False,
        related_name='+', verbose_name='اعتمدها',
    )

    class Meta:
        verbose_name = 'فاتورة بيع'
        verbose_name_plural = 'فواتير البيع'
        ordering = ['-id']

    def __str__(self):
        return self.reference

    @property
    def reference(self):
        return f'SI-{self.pk}' if self.pk else 'SI-جديدة'

    @property
    def effective_rate(self):
        """السعر المثبت بعد الاعتماد، وقبله آخر سعر صرف"""
        if self.exchange_rate is not None:
            return self.exchange_rate
        current = ExchangeRate.current()
        return current.rate if current else None

    @property
    def total_usd(self):
        return sum(
            (i.line_total_usd for i in self.items.all()), Decimal('0'),
        ).quantize(CENT, ROUND_HALF_UP)

    @property
    def total_sdg(self):
        rate = self.effective_rate
        if rate is None:
            return None
        return (self.total_usd * rate).quantize(CENT, ROUND_HALF_UP)

    @transaction.atomic
    def confirm(self, user):
        if self.status != self.Status.DRAFT:
            raise ValidationError('يمكن اعتماد المسودات فقط.')
        items = list(self.items.select_related('product'))
        if not items:
            raise ValidationError(f'{self.reference}: أضف منتجات قبل الاعتماد.')

        current = ExchangeRate.current()
        if current is None:
            raise ValidationError(
                f'{self.reference}: لا يوجد سعر صرف مسجل في النظام.'
            )

        # التحقق من الرصيد (مع تجميع البنود المكررة لنفس المنتج)
        needed = defaultdict(Decimal)
        products = {}
        for item in items:
            needed[item.product_id] += item.quantity
            products[item.product_id] = item.product
        for product_id, qty in needed.items():
            available = StockMovement.balance(products[product_id], self.warehouse)
            if available < qty:
                raise ValidationError(
                    f'{self.reference}: رصيد "{products[product_id].name}" '
                    f'غير كافٍ (المتاح {available}، المطلوب {qty}).'
                )

        # تثبيت الأسعار والتكلفة وتسجيل الحركات
        for item in items:
            if item.unit_price_usd is None:
                item.unit_price_usd = item.product.price_usd
            item.unit_cost_usd = item.product.cost_usd
            item.save(update_fields=['unit_price_usd', 'unit_cost_usd'])

            StockMovement.objects.create(
                product=item.product, warehouse=self.warehouse,
                movement_type=StockMovement.MovementType.SALE,
                quantity=-item.quantity, reference=self.reference,
                created_by=user,
            )

        self.exchange_rate = current.rate
        self.status = self.Status.CONFIRMED
        self.confirmed_at = timezone.now()
        self.confirmed_by = user
        self.save()

    @transaction.atomic
    def cancel(self, user):
        if self.status != self.Status.DRAFT:
            raise ValidationError(
                'لا يمكن إلغاء فاتورة معتمدة. استخدم المرتجعات.'
            )
        self.status = self.Status.CANCELLED
        self.save()


class SalesInvoiceItem(models.Model):
    invoice = models.ForeignKey(
        SalesInvoice, on_delete=models.CASCADE,
        related_name='items', verbose_name='الفاتورة',
    )
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, verbose_name='المنتج',
    )
    quantity = models.DecimalField(
        'الكمية', max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    unit_price_usd = models.DecimalField(
        'سعر الوحدة $', max_digits=14, decimal_places=2,
        null=True, blank=True,
        validators=[MinValueValidator(Decimal('0'))],
        help_text='يُعبّأ تلقائياً من سعر المنتج عند الاعتماد.',
    )
    unit_cost_usd = models.DecimalField(
        'تكلفة الوحدة $', max_digits=14, decimal_places=2,
        null=True, blank=True, editable=False,
    )

    class Meta:
        verbose_name = 'بند بيع'
        verbose_name_plural = 'بنود البيع'

    def __str__(self):
        return f'{self.invoice.reference} | {self.product} × {self.quantity}'

    @property
    def effective_price_usd(self):
        if self.unit_price_usd is not None:
            return self.unit_price_usd
        return self.product.price_usd

    @property
    def line_total_usd(self):
        return (self.quantity * self.effective_price_usd).quantize(
            CENT, ROUND_HALF_UP
        )


# ------------------------------------------------------------
# عروض الأسعار
# ------------------------------------------------------------
class Quotation(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', 'مسودة'
        ISSUED = 'issued', 'صادر'
        CONVERTED = 'converted', 'تم تحويله لفاتورة'
        CANCELLED = 'cancelled', 'ملغي'

    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT,
        null=True, blank=True, verbose_name='العميل',
    )
    warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, verbose_name='المخزن',
    )
    date = models.DateField('التاريخ', default=timezone.localdate)
    valid_until = models.DateField('صالح لحدي', null=True, blank=True)
    exchange_rate = models.DecimalField(
        'سعر الصرف المثبت', max_digits=12, decimal_places=2,
        null=True, blank=True, editable=False,
    )
    status = models.CharField(
        'الحالة', max_length=10,
        choices=Status.choices, default=Status.DRAFT,
    )
    note = models.CharField('ملاحظة', max_length=200, blank=True)
    invoice = models.OneToOneField(
        SalesInvoice, on_delete=models.SET_NULL,
        null=True, blank=True, editable=False,
        related_name='quotation', verbose_name='الفاتورة الناتجة',
    )

    created_at = models.DateTimeField('تاريخ الإنشاء', auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, editable=False,
        related_name='+', verbose_name='أنشأه',
    )

    class Meta:
        verbose_name = 'عرض سعر'
        verbose_name_plural = 'عروض الأسعار'
        ordering = ['-id']

    def __str__(self):
        return self.reference

    @property
    def reference(self):
        return f'QT-{self.pk}' if self.pk else 'QT-جديد'

    @property
    def effective_rate(self):
        if self.exchange_rate is not None:
            return self.exchange_rate
        current = ExchangeRate.current()
        return current.rate if current else None

    @property
    def total_usd(self):
        return sum(
            (i.line_total_usd for i in self.items.all()), Decimal('0'),
        ).quantize(CENT, ROUND_HALF_UP)

    @property
    def total_sdg(self):
        rate = self.effective_rate
        if rate is None:
            return None
        return (self.total_usd * rate).quantize(CENT, ROUND_HALF_UP)

    @transaction.atomic
    def issue(self, user):
        if self.status != self.Status.DRAFT:
            raise ValidationError('يمكن إصدار المسودات فقط.')
        items = list(self.items.select_related('product'))
        if not items:
            raise ValidationError(f'{self.reference}: أضف منتجات قبل الإصدار.')
        current = ExchangeRate.current()
        if current is None:
            raise ValidationError(
                f'{self.reference}: لا يوجد سعر صرف مسجل في النظام.'
            )
        for item in items:
            if item.unit_price_usd is None:
                item.unit_price_usd = item.product.price_usd
                item.save(update_fields=['unit_price_usd'])
        self.exchange_rate = current.rate
        self.status = self.Status.ISSUED
        self.save()

    @transaction.atomic
    def convert_to_invoice(self, user):
        if self.status != self.Status.ISSUED:
            raise ValidationError('يمكن تحويل العروض الصادرة فقط.')
        if self.valid_until and self.valid_until < timezone.localdate():
            raise ValidationError(f'{self.reference}: انتهت صلاحية عرض السعر.')
        invoice = SalesInvoice.objects.create(
            customer=self.customer, warehouse=self.warehouse,
            note=f'من عرض السعر {self.reference}', created_by=user,
        )
        for item in self.items.all():
            SalesInvoiceItem.objects.create(
                invoice=invoice, product=item.product,
                quantity=item.quantity, unit_price_usd=item.unit_price_usd,
            )
        self.invoice = invoice
        self.status = self.Status.CONVERTED
        self.save()
        return invoice

    @transaction.atomic
    def cancel(self, user):
        if self.status not in (self.Status.DRAFT, self.Status.ISSUED):
            raise ValidationError('لا يمكن إلغاء هذا العرض.')
        self.status = self.Status.CANCELLED
        self.save()


class QuotationItem(models.Model):
    quotation = models.ForeignKey(
        Quotation, on_delete=models.CASCADE,
        related_name='items', verbose_name='عرض السعر',
    )
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, verbose_name='المنتج',
    )
    quantity = models.DecimalField(
        'الكمية', max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    unit_price_usd = models.DecimalField(
        'سعر الوحدة $', max_digits=14, decimal_places=2,
        null=True, blank=True,
        validators=[MinValueValidator(Decimal('0'))],
        help_text='يُعبّأ تلقائياً من سعر المنتج عند الإصدار.',
    )

    class Meta:
        verbose_name = 'بند عرض سعر'
        verbose_name_plural = 'بنود عرض السعر'

    def __str__(self):
        return f'{self.product} × {self.quantity}'

    @property
    def effective_price_usd(self):
        if self.unit_price_usd is not None:
            return self.unit_price_usd
        return self.product.price_usd

    @property
    def line_total_usd(self):
        return (self.quantity * self.effective_price_usd).quantize(
            CENT, ROUND_HALF_UP
        )


# ------------------------------------------------------------
# المرتجعات
# ------------------------------------------------------------
class SalesReturn(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', 'مسودة'
        CONFIRMED = 'confirmed', 'معتمد'
        CANCELLED = 'cancelled', 'ملغي'

    invoice = models.ForeignKey(
        SalesInvoice, on_delete=models.PROTECT,
        related_name='returns', verbose_name='فاتورة البيع الأصلية',
    )
    date = models.DateField('التاريخ', default=timezone.localdate)
    status = models.CharField(
        'الحالة', max_length=10,
        choices=Status.choices, default=Status.DRAFT,
    )
    note = models.CharField('سبب الإرجاع', max_length=200, blank=True)

    created_at = models.DateTimeField('تاريخ الإنشاء', auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, editable=False,
        related_name='+', verbose_name='أنشأه',
    )
    confirmed_at = models.DateTimeField('تاريخ الاعتماد', null=True, blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, editable=False,
        related_name='+', verbose_name='اعتمده',
    )

    class Meta:
        verbose_name = 'مرتجع بيع'
        verbose_name_plural = 'مرتجعات البيع'
        ordering = ['-id']

    def __str__(self):
        return self.reference

    @property
    def reference(self):
        return f'SR-{self.pk}' if self.pk else 'SR-جديد'

    @property
    def warehouse(self):
        return self.invoice.warehouse

    def clean(self):
        if self.invoice_id and self.invoice.status != SalesInvoice.Status.CONFIRMED:
            raise ValidationError('يمكن الإرجاع من الفواتير المعتمدة فقط.')

    @property
    def refund_usd(self):
        return sum(
            (i.line_refund_usd for i in self.items.all()), Decimal('0'),
        ).quantize(CENT, ROUND_HALF_UP)

    @property
    def refund_sdg(self):
        rate = self.invoice.exchange_rate
        if rate is None:
            return None
        return (self.refund_usd * rate).quantize(CENT, ROUND_HALF_UP)

    @transaction.atomic
    def confirm(self, user):
        if self.status != self.Status.DRAFT:
            raise ValidationError('يمكن اعتماد المسودات فقط.')
        if self.invoice.status != SalesInvoice.Status.CONFIRMED:
            raise ValidationError(
                f'{self.reference}: الفاتورة الأصلية غير معتمدة.'
            )
        items = list(
            self.items.select_related('invoice_item__product')
        )
        if not items:
            raise ValidationError(f'{self.reference}: أضف بنود للمرتجع.')

        # تجميع الكميات لكل بند أصلي والتحقق منها
        wanted = defaultdict(Decimal)
        originals = {}
        for item in items:
            if item.invoice_item.invoice_id != self.invoice_id:
                raise ValidationError(
                    f'{self.reference}: البند "{item.invoice_item}" '
                    f'لا يتبع الفاتورة {self.invoice.reference}.'
                )
            wanted[item.invoice_item_id] += item.quantity
            originals[item.invoice_item_id] = item.invoice_item

        for inv_item_id, qty in wanted.items():
            inv_item = originals[inv_item_id]
            already = SalesReturnItem.objects.filter(
                invoice_item=inv_item,
                sales_return__status=self.Status.CONFIRMED,
            ).aggregate(t=Sum('quantity'))['t'] or Decimal('0')
            remaining = inv_item.quantity - already
            if qty > remaining:
                raise ValidationError(
                    f'{self.reference}: "{inv_item.product.name}" '
                    f'المتاح للإرجاع {remaining} فقط، والمطلوب {qty}.'
                )

        for item in items:
            StockMovement.objects.create(
                product=item.invoice_item.product,
                warehouse=self.invoice.warehouse,
                movement_type=StockMovement.MovementType.SALE_RETURN,
                quantity=item.quantity, reference=self.reference,
                created_by=user,
            )

        self.status = self.Status.CONFIRMED
        self.confirmed_at = timezone.now()
        self.confirmed_by = user
        self.save()

    @transaction.atomic
    def cancel(self, user):
        if self.status != self.Status.DRAFT:
            raise ValidationError('يمكن إلغاء المسودات فقط.')
        self.status = self.Status.CANCELLED
        self.save()


class SalesReturnItem(models.Model):
    sales_return = models.ForeignKey(
        SalesReturn, on_delete=models.CASCADE,
        related_name='items', verbose_name='المرتجع',
    )
    invoice_item = models.ForeignKey(
        SalesInvoiceItem, on_delete=models.PROTECT,
        related_name='return_items', verbose_name='البند الأصلي',
    )
    quantity = models.DecimalField(
        'الكمية المرتجعة', max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )

    class Meta:
        verbose_name = 'بند مرتجع'
        verbose_name_plural = 'بنود المرتجع'

    def __str__(self):
        return f'{self.invoice_item.product} × {self.quantity}'

    @property
    def line_refund_usd(self):
        return (self.quantity * self.invoice_item.unit_price_usd).quantize(
            CENT, ROUND_HALF_UP
        )