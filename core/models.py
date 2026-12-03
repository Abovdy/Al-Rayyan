from django.conf import settings
from django.db import models
from django.utils import timezone


class Branch(models.Model):
    name = models.CharField('اسم الفرع', max_length=100)
    address = models.CharField('العنوان', max_length=200, blank=True)
    phone = models.CharField('الهاتف', max_length=30, blank=True)
    is_active = models.BooleanField('نشط', default=True)

    class Meta:
        verbose_name = 'فرع'
        verbose_name_plural = 'الفروع'

    def __str__(self):
        return self.name


class Warehouse(models.Model):
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT,
        related_name='warehouses', verbose_name='الفرع',
    )
    name = models.CharField('اسم المخزن', max_length=100)
    is_active = models.BooleanField('نشط', default=True)

    class Meta:
        verbose_name = 'مخزن'
        verbose_name_plural = 'المخازن'

    def __str__(self):
        return f'{self.branch.name} - {self.name}'


class ExchangeRate(models.Model):
    rate = models.DecimalField(
        'سعر الدولار بالجنيه', max_digits=12, decimal_places=2,
    )
    effective_from = models.DateTimeField('ساري من', default=timezone.now)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, editable=False, verbose_name='أضيف بواسطة',
    )
    note = models.CharField('ملاحظة', max_length=200, blank=True)

    class Meta:
        verbose_name = 'سعر صرف'
        verbose_name_plural = 'أسعار الصرف'
        ordering = ['-effective_from', '-id']

    def __str__(self):
        return f'{self.rate} ({self.effective_from:%Y-%m-%d %H:%M})'

    @classmethod
    def current(cls):
        """آخر سعر صرف مسجل"""
        return cls.objects.first()