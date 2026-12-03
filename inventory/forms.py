from django import forms
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet, inlineformset_factory

from accounts.models import get_user_warehouses
from catalog.models import Product
from core.models import Warehouse

from .models import StockTransfer, StockTransferItem


class TransferForm(forms.ModelForm):
    class Meta:
        model = StockTransfer
        fields = ('from_warehouse', 'to_warehouse', 'is_loan', 'note')
        widgets = {
            'from_warehouse': forms.Select(attrs={'class': 'input'}),
            'to_warehouse': forms.Select(attrs={'class': 'input'}),
            'is_loan': forms.CheckboxInput(attrs={'class': 'check'}),
            'note': forms.TextInput(
                attrs={'class': 'input', 'placeholder': 'ملاحظة (اختياري)'},
            ),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['from_warehouse'].queryset = (
            get_user_warehouses(user).filter(is_active=True)
            .select_related('branch')
        )
        self.fields['from_warehouse'].empty_label = None
        self.fields['to_warehouse'].queryset = (
            Warehouse.objects.filter(is_active=True).select_related('branch')
        )
        self.fields['to_warehouse'].empty_label = 'اختر المخزن المستلم'


class TransferItemForm(forms.ModelForm):
    class Meta:
        model = StockTransferItem
        fields = ('product', 'quantity')
        widgets = {
            'product': forms.Select(attrs={'class': 'input product-select'}),
            'quantity': forms.NumberInput(
                attrs={'class': 'input qty', 'step': '0.01', 'min': '0.01'},
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['product'].queryset = (
            Product.objects.filter(is_active=True).order_by('name')
        )
        self.fields['product'].empty_label = 'اختر المنتج'


class BaseTransferItemFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        seen = set()
        live = 0
        for form in self.forms:
            data = getattr(form, 'cleaned_data', None)
            if not data or data.get('DELETE'):
                continue
            product = data.get('product')
            if product is None:
                continue
            live += 1
            if product.pk in seen:
                raise ValidationError(
                    'لا تكرر نفس المنتج في أكثر من بند، اجمع الكميات في بند واحد.'
                )
            seen.add(product.pk)
        if live == 0:
            raise ValidationError('أضف منتجاً واحداً على الأقل.')


def transfer_formset_class():
    return inlineformset_factory(
        StockTransfer, StockTransferItem,
        form=TransferItemForm, formset=BaseTransferItemFormSet,
        extra=1, can_delete=True,
    )