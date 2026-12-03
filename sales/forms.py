from datetime import timedelta

from django import forms
from django.forms import inlineformset_factory
from django.utils import timezone

from accounts.models import get_user_warehouses
from catalog.models import Product

from .models import (
    Customer, Quotation, QuotationItem, SalesInvoice, SalesInvoiceItem,
)


def _scope_common_fields(form, user):
    form.fields['customer'].queryset = Customer.objects.filter(is_active=True)
    form.fields['customer'].empty_label = 'عميل نقدي (غير مسجل)'
    form.fields['warehouse'].queryset = (
        get_user_warehouses(user).filter(is_active=True)
    )
    form.fields['warehouse'].empty_label = None
    if not user.is_superuser:
        # الموظف لا يغيّر تاريخ المستند
        form.fields['date'].disabled = True


class InvoiceForm(forms.ModelForm):
    class Meta:
        model = SalesInvoice
        fields = ('customer', 'warehouse', 'date', 'note')
        widgets = {
            'customer': forms.Select(attrs={'class': 'input'}),
            'warehouse': forms.Select(attrs={'class': 'input'}),
            'date': forms.DateInput(
                attrs={'class': 'input', 'type': 'date'}, format='%Y-%m-%d',
            ),
            'note': forms.TextInput(
                attrs={'class': 'input', 'placeholder': 'ملاحظة (اختياري)'},
            ),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        _scope_common_fields(self, user)


class QuotationForm(forms.ModelForm):
    class Meta:
        model = Quotation
        fields = ('customer', 'warehouse', 'date', 'valid_until', 'note')
        widgets = {
            'customer': forms.Select(attrs={'class': 'input'}),
            'warehouse': forms.Select(attrs={'class': 'input'}),
            'date': forms.DateInput(
                attrs={'class': 'input', 'type': 'date'}, format='%Y-%m-%d',
            ),
            'valid_until': forms.DateInput(
                attrs={'class': 'input', 'type': 'date'}, format='%Y-%m-%d',
            ),
            'note': forms.TextInput(
                attrs={'class': 'input', 'placeholder': 'ملاحظة (اختياري)'},
            ),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        _scope_common_fields(self, user)
        if not self.instance.pk:
            self.initial['valid_until'] = timezone.localdate() + timedelta(days=7)


class ItemForm(forms.ModelForm):
    class Meta:
        model = SalesInvoiceItem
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


class ManagerItemForm(ItemForm):
    """للمدير: يقدر يكتب سعراً مخصصاً للبند"""

    class Meta(ItemForm.Meta):
        fields = ('product', 'quantity', 'unit_price_usd')
        widgets = {
            **ItemForm.Meta.widgets,
            'unit_price_usd': forms.NumberInput(
                attrs={
                    'class': 'input price', 'step': '0.01', 'min': '0',
                    'placeholder': 'السعر $',
                },
            ),
        }


def item_formset_class(user):
    return inlineformset_factory(
        SalesInvoice, SalesInvoiceItem,
        form=ManagerItemForm if user.is_superuser else ItemForm,
        extra=1, can_delete=True,
    )


def quotation_formset_class(user):
    return inlineformset_factory(
        Quotation, QuotationItem,
        form=ManagerItemForm if user.is_superuser else ItemForm,
        extra=1, can_delete=True,
    )