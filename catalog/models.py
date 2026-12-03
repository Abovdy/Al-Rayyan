from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import models

from core.models import ExchangeRate


class Category(models.Model):
    name = models.CharField('اسم التصنيف', max_length=100, unique=True)

    class Meta:
        verbose_name = 'تصنيف'
        verbose_name_plural = 'التصنيفات'

    def __str__(self):
        return self.name


class Product(models.Model):
    class PricingMode(models.TextChoices):
        MARGIN = 'margin', 'هامش ربح نسبي'
        FIXED = 'fixed', 'سعر ثابت بالدولار'

    code = models.CharField('كود المنتج', max_length=50, unique=True)
    name = models.CharField('اسم المنتج', max_length=200)
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT,
        null=True, blank=True, verbose_name='التصنيف',
    )
    unit = models.CharField('الوحدة', max_length=30, default='قطعة')

    cost_usd = models.DecimalField(
        'التكلفة بالدولار', max_digits=12, decimal_places=2, default=0,
    )
    pricing_mode = models.CharField(
        'طريقة التسعير', max_length=10,
        choices=PricingMode.choices, default=PricingMode.MARGIN,
    )
    margin_percent = models.DecimalField(
        'هامش الربح %', max_digits=6, decimal_places=2,
        null=True, blank=True,
    )
    fixed_price_usd = models.DecimalField(
        'السعر الثابت بالدولار', max_digits=12, decimal_places=2,
        null=True, blank=True,
    )

    is_active = models.BooleanField('نشط', default=True)
    notes = models.TextField('ملاحظات', blank=True)

    class Meta:
        verbose_name = 'منتج'
        verbose_name_plural = 'المنتجات'
        ordering = ['name']

    def __str__(self):
        return f'{self.code} - {self.name}'

    def clean(self):
        if self.pricing_mode == self.PricingMode.MARGIN and self.margin_percent is None:
            raise ValidationError({'margin_percent': 'أدخل نسبة الهامش.'})
        if self.pricing_mode == self.PricingMode.FIXED and self.fixed_price_usd is None:
            raise ValidationError({'fixed_price_usd': 'أدخل السعر الثابت.'})

    @property
    def price_usd(self):
        """سعر البيع بالدولار حسب طريقة التسعير"""
        if self.pricing_mode == self.PricingMode.FIXED:
            price = self.fixed_price_usd or Decimal('0')
        else:
            margin = self.margin_percent or Decimal('0')
            price = self.cost_usd * (1 + margin / 100)
        return price.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    @property
    def price_sdg(self):
        """سعر البيع بالجنيه حسب آخر سعر صرف"""
        rate = ExchangeRate.current()
        if rate is None:
            return None
        return (self.price_usd * rate.rate).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )

    @property
    def cost_sdg(self):
        rate = ExchangeRate.current()
        if rate is None:
            return None
        return (self.cost_usd * rate.rate).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )