from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from core.models import Branch, ExchangeRate

CENT = Decimal('0.01')


class ExpenseCategory(models.Model):
    name = models.CharField('اسم التصنيف', max_length=100, unique=True)

    class Meta:
        verbose_name = 'تصنيف منصرف'
        verbose_name_plural = 'تصنيفات المنصرفات'
        ordering = ['name']

    def __str__(self):
        return self.name


class Expense(models.Model):
    class Currency(models.TextChoices):
        USD = 'USD', 'دولار'
        SDG = 'SDG', 'جنيه سوداني'

    class Status(models.TextChoices):
        ACTIVE = 'active', 'ساري'
        CANCELLED = 'cancelled', 'ملغي'

    category = models.ForeignKey(
        ExpenseCategory, on_delete=models.PROTECT, verbose_name='التصنيف',
    )
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, verbose_name='الفرع',
    )
    date = models.DateField('التاريخ', default=timezone.localdate)
    description = models.CharField('الوصف', max_length=200)
    amount = models.DecimalField(
        'المبلغ', max_digits=14, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    currency = models.CharField(
        'العملة', max_length=3,
        choices=Currency.choices, default=Currency.SDG,
    )
    exchange_rate = models.DecimalField(
        'سعر الصرف المثبت', max_digits=12, decimal_places=2,
        null=True, blank=True, editable=False,
    )
    status = models.CharField(
        'الحالة', max_length=10,
        choices=Status.choices, default=Status.ACTIVE,
    )

    created_at = models.DateTimeField('تاريخ الإنشاء', auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, editable=False,
        related_name='+', verbose_name='سجّله',
    )

    class Meta:
        verbose_name = 'منصرف'
        verbose_name_plural = 'المنصرفات'
        ordering = ['-date', '-id']

    def __str__(self):
        return f'EX-{self.pk} | {self.description}' if self.pk else self.description

    @property
    def reference(self):
        return f'EX-{self.pk}' if self.pk else 'EX-جديد'

    def clean(self):
        if self.exchange_rate is None and ExchangeRate.current() is None:
            raise ValidationError('لا يوجد سعر صرف مسجل في النظام.')

    def save(self, *args, **kwargs):
        if self.exchange_rate is None:
            current = ExchangeRate.current()
            if current is not None:
                self.exchange_rate = current.rate
        super().save(*args, **kwargs)

    @property
    def amount_usd(self):
        if self.currency == self.Currency.USD:
            return self.amount
        if not self.exchange_rate:
            return None
        return (self.amount / self.exchange_rate).quantize(CENT, ROUND_HALF_UP)

    @property
    def amount_sdg(self):
        if self.currency == self.Currency.SDG:
            return self.amount
        if not self.exchange_rate:
            return None
        return (self.amount * self.exchange_rate).quantize(CENT, ROUND_HALF_UP)

    def cancel(self, user):
        if self.status != self.Status.ACTIVE:
            raise ValidationError('هذا المنصرف ملغي مسبقاً.')
        self.status = self.Status.CANCELLED
        self.save()