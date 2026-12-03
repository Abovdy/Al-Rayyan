from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import Sum
from django.utils import timezone

from catalog.models import Product
from core.models import Warehouse


class StockMovement(models.Model):
    class MovementType(models.TextChoices):
        OPENING = 'opening', 'رصيد افتتاحي'
        PURCHASE = 'purchase', 'شراء'
        SALE = 'sale', 'بيع'
        SALE_RETURN = 'sale_return', 'مرتجع بيع'
        TRANSFER_OUT = 'transfer_out', 'تحويل خارج'
        TRANSFER_IN = 'transfer_in', 'تحويل داخل'
        ADJUSTMENT = 'adjustment', 'تسوية'

    IN_TYPES = ('opening', 'purchase', 'sale_return', 'transfer_in')
    OUT_TYPES = ('sale', 'transfer_out')

    product = models.ForeignKey(
        Product, on_delete=models.PROTECT,
        related_name='movements', verbose_name='المنتج',
    )
    warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT,
        related_name='movements', verbose_name='المخزن',
    )
    movement_type = models.CharField(
        'نوع الحركة', max_length=20, choices=MovementType.choices,
    )
    quantity = models.DecimalField(
        'الكمية (+ دخول / - خروج)', max_digits=12, decimal_places=2,
    )
    date = models.DateTimeField('التاريخ', default=timezone.now)
    reference = models.CharField('المرجع', max_length=100, blank=True)
    note = models.CharField('ملاحظة', max_length=200, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, editable=False, verbose_name='أضيف بواسطة',
    )

    class Meta:
        verbose_name = 'حركة مخزون'
        verbose_name_plural = 'حركات المخزون'
        ordering = ['-date', '-id']
        indexes = [models.Index(fields=['product', 'warehouse'])]

    def __str__(self):
        return f'{self.product} | {self.warehouse} | {self.quantity}'

    def clean(self):
        if self.quantity is None:
            return
        if self.quantity == 0:
            raise ValidationError({'quantity': 'الكمية لا يمكن أن تكون صفر.'})
        if self.movement_type in self.IN_TYPES and self.quantity < 0:
            raise ValidationError({'quantity': 'هذا النوع يجب أن تكون كميته موجبة.'})
        if self.movement_type in self.OUT_TYPES and self.quantity > 0:
            raise ValidationError({'quantity': 'هذا النوع يجب أن تكون كميته سالبة.'})

    @classmethod
    def balance(cls, product, warehouse):
        """رصيد منتج في مخزن معين"""
        total = cls.objects.filter(
            product=product, warehouse=warehouse,
        ).aggregate(t=Sum('quantity'))['t']
        return total or Decimal('0')


class StockTransfer(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', 'مسودة'
        SENT = 'sent', 'مرسل (في الطريق)'
        RECEIVED = 'received', 'مستلم'
        CANCELLED = 'cancelled', 'ملغي'

    from_warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT,
        related_name='transfers_out', verbose_name='من مخزن',
    )
    to_warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT,
        related_name='transfers_in', verbose_name='إلى مخزن',
    )
    status = models.CharField(
        'الحالة', max_length=10,
        choices=Status.choices, default=Status.DRAFT,
    )
    is_loan = models.BooleanField('استلاف (يجب إرجاعه)', default=False)
    loan_returned = models.BooleanField('تم إرجاع الاستلاف', default=False)
    note = models.CharField('ملاحظة', max_length=200, blank=True)

    created_at = models.DateTimeField('تاريخ الإنشاء', auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, editable=False,
        related_name='+', verbose_name='أنشأه',
    )
    sent_at = models.DateTimeField('تاريخ الإرسال', null=True, blank=True)
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, editable=False,
        related_name='+', verbose_name='أرسله',
    )
    received_at = models.DateTimeField('تاريخ الاستلام', null=True, blank=True)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, editable=False,
        related_name='+', verbose_name='استلمه',
    )

    class Meta:
        verbose_name = 'تحويل مخزني'
        verbose_name_plural = 'التحويلات المخزنية'
        ordering = ['-id']

    def __str__(self):
        return f'{self.reference}: {self.from_warehouse} ← {self.to_warehouse}'

    @property
    def reference(self):
        return f'TR-{self.pk}' if self.pk else 'TR-جديد'

    def clean(self):
        if self.from_warehouse_id and self.from_warehouse_id == self.to_warehouse_id:
            raise ValidationError('المخزن المرسِل والمستلِم لا يمكن أن يكونا نفس المخزن.')

    @transaction.atomic
    def send(self, user):
        if self.status != self.Status.DRAFT:
            raise ValidationError('يمكن إرسال المسودات فقط.')
        items = list(self.items.select_related('product'))
        if not items:
            raise ValidationError(f'{self.reference}: أضف منتجات قبل الإرسال.')
        for item in items:
            available = StockMovement.balance(item.product, self.from_warehouse)
            if available < item.quantity:
                raise ValidationError(
                    f'{self.reference}: رصيد "{item.product.name}" غير كافٍ '
                    f'(المتاح {available}، المطلوب {item.quantity}).'
                )
        for item in items:
            StockMovement.objects.create(
                product=item.product, warehouse=self.from_warehouse,
                movement_type=StockMovement.MovementType.TRANSFER_OUT,
                quantity=-item.quantity, reference=self.reference,
                created_by=user,
            )
        self.status = self.Status.SENT
        self.sent_at = timezone.now()
        self.sent_by = user
        self.save()

    @transaction.atomic
    def receive(self, user):
        if self.status != self.Status.SENT:
            raise ValidationError('يمكن استلام التحويلات المرسلة فقط.')
        for item in self.items.select_related('product'):
            StockMovement.objects.create(
                product=item.product, warehouse=self.to_warehouse,
                movement_type=StockMovement.MovementType.TRANSFER_IN,
                quantity=item.quantity, reference=self.reference,
                created_by=user,
            )
        self.status = self.Status.RECEIVED
        self.received_at = timezone.now()
        self.received_by = user
        self.save()

    @transaction.atomic
    def cancel(self, user):
        if self.status == self.Status.DRAFT:
            self.status = self.Status.CANCELLED
            self.save()
            return
        if self.status != self.Status.SENT:
            raise ValidationError('لا يمكن إلغاء هذا التحويل.')
        # البضاعة المرسلة ترجع للمخزن المرسِل
        for item in self.items.select_related('product'):
            StockMovement.objects.create(
                product=item.product, warehouse=self.from_warehouse,
                movement_type=StockMovement.MovementType.TRANSFER_IN,
                quantity=item.quantity, reference=self.reference,
                note='إلغاء تحويل', created_by=user,
            )
        self.status = self.Status.CANCELLED
        self.save()


class StockTransferItem(models.Model):
    transfer = models.ForeignKey(
        StockTransfer, on_delete=models.CASCADE,
        related_name='items', verbose_name='التحويل',
    )
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, verbose_name='المنتج',
    )
    quantity = models.DecimalField(
        'الكمية', max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )

    class Meta:
        verbose_name = 'بند تحويل'
        verbose_name_plural = 'بنود التحويل'

    def __str__(self):
        return f'{self.product} × {self.quantity}'