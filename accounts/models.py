from django.conf import settings
from django.db import models

from core.models import Branch, Warehouse


class UserProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='profile', verbose_name='المستخدم',
    )
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT,
        null=True, blank=True, verbose_name='الفرع',
    )
    warehouses = models.ManyToManyField(
        Warehouse, blank=True, verbose_name='المخازن المسموحة',
    )
    phone = models.CharField('الهاتف', max_length=30, blank=True)

    class Meta:
        verbose_name = 'ملف موظف'
        verbose_name_plural = 'ملفات الموظفين'

    def __str__(self):
        return f'ملف {self.user.get_username()}'


def get_user_warehouses(user):
    """المخازن التي يحق للمستخدم رؤيتها: المدير الكل، والموظف مخازنو فقط"""
    if user.is_superuser:
        return Warehouse.objects.all()
    profile = getattr(user, 'profile', None)
    if profile is None:
        return Warehouse.objects.none()
    return profile.warehouses.all()