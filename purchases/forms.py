from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.forms import BaseInlineFormSet, inlineformset_factory

from catalog.models import Product
from core.models import Warehouse

from .models import Purchase, PurchaseItem, Supplier


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ('name', 'phone', 'address', 'is_active')
        widgets = {
            'name': forms.TextInput(attrs={'class': 'input', 'autofocus': True}),
            'phone': forms.TextInput(attrs={'class': 'input'}),
            'address': forms.TextInput(attrs={'class': 'input'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'check'}),
        }

    def clean_name(self):
        name = ' '.join(self.cleaned_data['name'].split())
        clash = Supplier.objects.filter(name__iexact=name)
        if self.instance.pk:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise ValidationError('يوجد مورد مسجل بنفس الاسم.')
        return name


class PurchaseForm(forms.ModelForm):
    class Meta:
        model = Purchase
        fields = (
            'supplier', 'warehouse', 'date', 'supplier_invoice_no',
            'currency', 'exchange_rate', 'note',
        )
        widgets = {
            'supplier': forms.Select(attrs={'class': 'input'}),
            'warehouse': forms.Select(attrs={'class': 'input'}),
            'date': forms.DateInput(
                attrs={'class': 'input', 'type': 'date'}, format='%Y-%m-%d',
            ),
            'supplier_invoice_no': forms.TextInput(attrs={'class': 'input'}),
            'currency': forms.Select(attrs={'class': 'input'}),
            'exchange_rate': forms.NumberInput(attrs={
                'class': 'input', 'step': '0.01', 'min': '0.01',
                'placeholder': 'اتركه فارغاً لاستخدام آخر سعر',
            }),
            'note': forms.TextInput(
                attrs={'class': 'input', 'placeholder': 'ملاحظة (اختياري)'},
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['supplier'].queryset = Supplier.objects.filter(
            Q(is_active=True) | Q(pk=self.instance.supplier_id)
        )
        self.fields['supplier'].empty_label = 'اختر المورد'
        self.fields['warehouse'].queryset = (
            Warehouse.objects.filter(is_active=True).select_related('branch')
        )
        self.fields['warehouse'].empty_label = 'اختر المخزن'
        self.fields['exchange_rate'].required = False

    def clean_exchange_rate(self):
        value = self.cleaned_data.get('exchange_rate')
        if value is not None and value <= 0:
            raise ValidationError('سعر الصرف لازم يكون أكبر من صفر.')
        return value


class PurchaseItemForm(forms.ModelForm):
    class Meta:
        model = PurchaseItem
        fields = ('product', 'quantity', 'unit_price')
        widgets = {
            'product': forms.Select(attrs={'class': 'input product-select'}),
            'quantity': forms.NumberInput(
                attrs={'class': 'input qty', 'step': '0.01', 'min': '0.01'},
            ),
            'unit_price': forms.NumberInput(
                attrs={'class': 'input price', 'step': '0.01', 'min': '0.01'},
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['product'].queryset = (
            Product.objects.filter(is_active=True).order_by('name')
        )
        self.fields['product'].empty_label = 'اختر المنتج'

    def clean_unit_price(self):
        price = self.cleaned_data['unit_price']
        if price <= Decimal('0'):
            raise ValidationError('سعر الوحدة لازم يكون أكبر من صفر.')
        return price


class BasePurchaseItemFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        live = 0
        for form in self.forms:
            data = getattr(form, 'cleaned_data', None)
            if not data or data.get('DELETE'):
                continue
            if data.get('product') is not None:
                live += 1
        if live == 0:
            raise ValidationError('أضف منتجاً واحداً على الأقل.')


def purchase_formset_class():
    return inlineformset_factory(
        Purchase, PurchaseItem,
        form=PurchaseItemForm, formset=BasePurchaseItemFormSet,
        extra=1, can_delete=True,
    )