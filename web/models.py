from django.db import models


class CompanySettings(models.Model):
    """بيانات المنشأة: سجل واحد فقط"""
    name = models.CharField(
        'اسم المنشأة', max_length=150, default='AL Rayyan Solari',
    )
    phone = models.CharField('رقم الهاتف', max_length=60, blank=True)
    phone2 = models.CharField('هاتف آخر', max_length=60, blank=True)
    email = models.EmailField('البريد الإلكتروني', blank=True)
    address = models.CharField('العنوان', max_length=250, blank=True)
    commercial_register = models.CharField(
        'رقم السجل التجاري', max_length=60, blank=True,
    )
    invoice_note = models.CharField(
        'ملاحظة أسفل الفواتير وعروض الأسعار', max_length=300, blank=True,
    )
    updated_at = models.DateTimeField('آخر تعديل', auto_now=True)

    class Meta:
        verbose_name = 'إعدادات المنشأة'
        verbose_name_plural = 'إعدادات المنشأة'

    def __str__(self):
        return self.name

    @classmethod
    def load(cls):
        """يرجع سجل الإعدادات الوحيد، وينشئو لو ما موجود"""
        obj = cls.objects.first()
        if obj is None:
            obj = cls.objects.create()
        return obj