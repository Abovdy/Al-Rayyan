from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.utils import timezone

from catalog.models import Product
from core.models import ExchangeRate, Warehouse
from inventory.models import StockMovement


class Supplier(models.Model):
    name = models.CharField('اسم المورد', max_length=150)
    phone = models.CharField('الهاتف', max_length=30, blank=True)
    address = models.CharField('العنوان', max_length=200, blank=True)
    is_active = models.BooleanField('نشط', default=True)

    class Meta:
        verbose_name = 'مورد'
        verbose_name_plural = 'الموردين'
        ordering = ['name']

    def __str__(self):
        return self.name


class Purchase(models.Model):
    class Currency(models.TextChoices):
        USD = 'USD', 'دولار'
        SDG = 'SDG', 'جنيه سوداني'

    class Status(models.TextChoices):
        DRAFT = 'draft', 'مسودة'
        CONFIRMED = 'confirmed', 'معتمدة'
        CANCELLED = 'cancelled', 'ملغاة'

    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, verbose_name='المورد',
    )
    warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, verbose_name='المخزن المستلم',
    )
    date = models.DateField('تاريخ الفاتورة', default=timezone.localdate)
    supplier_invoice_no = models.CharField(
        'رقم فاتورة المورد', max_length=50, blank=True,
    )
    currency = models.CharField(
        'عملة الفاتورة', max_length=3,
        choices=Currency.choices, default=Currency.USD,
    )
    exchange_rate = models.DecimalField(
        'سعر الصرف المستخدم', max_digits=12, decimal_places=2,
        null=True, blank=True,
        help_text='اتركه فارغاً لاستخدام آخر سعر صرف مسجل عند الاعتماد.',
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
        verbose_name = 'فاتورة شراء'
        verbose_name_plural = 'فواتير الشراء'
        ordering = ['-id']

    def __str__(self):
        return f'{self.reference} - {self.supplier}'

    @property
    def reference(self):
        return f'PU-{self.pk}' if self.pk else 'PU-جديد'

    @property
    def total(self):
        """الإجمالي بعملة الفاتورة"""
        return sum(
            (i.quantity * i.unit_price for i in self.items.all()),
            Decimal('0'),
        )

    @property
    def total_usd(self):
        """الإجمالي بالدولار (بعد الاعتماد فقط)"""
        return sum(
            (i.quantity * i.unit_cost_usd for i in self.items.all()
             if i.unit_cost_usd is not None),
            Decimal('0'),
        )

    @transaction.atomic
    def confirm(self, user):
        if self.status != self.Status.DRAFT:
            raise ValidationError('يمكن اعتماد المسودات فقط.')
        items = list(self.items.select_related('product'))
        if not items:
            raise ValidationError(f'{self.reference}: أضف منتجات قبل الاعتماد.')

        if self.exchange_rate is None:
            current = ExchangeRate.current()
            if current is None:
                raise ValidationError(
                    f'{self.reference}: لا يوجد سعر صرف مسجل في النظام.'
                )
            self.exchange_rate = current.rate

        cent = Decimal('0.01')
        for item in items:
            if self.currency == self.Currency.USD:
                cost_usd = item.unit_price
            else:
                cost_usd = item.unit_price / self.exchange_rate
            item.unit_cost_usd = cost_usd.quantize(Decimal('0.0001'), ROUND_HALF_UP)
            item.save(update_fields=['unit_cost_usd'])

            StockMovement.objects.create(
                product=item.product, warehouse=self.warehouse,
                movement_type=StockMovement.MovementType.PURCHASE,
                quantity=item.quantity, reference=self.reference,
                created_by=user,
            )

            # آخر تكلفة شراء تصبح تكلفة المنتج الحالية
            item.product.cost_usd = item.unit_cost_usd.quantize(cent, ROUND_HALF_UP)
            item.product.save(update_fields=['cost_usd'])

        self.status = self.Status.CONFIRMED
        self.confirmed_at = timezone.now()
        self.confirmed_by = user
        self.save()

    @transaction.atomic
    def cancel(self, user):
        if self.status != self.Status.DRAFT:
            raise ValidationError(
                'لا يمكن إلغاء فاتورة معتمدة. صحّح المخزون بحركة تسوية.'
            )
        self.status = self.Status.CANCELLED
        self.save()


class PurchaseItem(models.Model):
    purchase = models.ForeignKey(
        Purchase, on_delete=models.CASCADE,
        related_name='items', verbose_name='الفاتورة',
    )
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, verbose_name='المنتج',
    )
    quantity = models.DecimalField(
        'الكمية', max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    unit_price = models.DecimalField(
        'سعر الوحدة (بعملة الفاتورة)', max_digits=14, decimal_places=2,
        validators=[MinValueValidator(Decimal('0'))],
    )
    unit_cost_usd = models.DecimalField(
        'تكلفة الوحدة بالدولار', max_digits=14, decimal_places=4,
        null=True, blank=True, editable=False,
    )

    class Meta:
        verbose_name = 'بند شراء'
        verbose_name_plural = 'بنود الشراء'

    def __str__(self):
        return f'{self.product} × {self.quantity}'

    @property
    def line_total(self):
        return self.quantity * self.unit_price