from decimal import Decimal

from django import forms
from django.db.models import Max

from core.models import Warehouse

from .models import Category, Product


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ('name',)
        widgets = {
            'name': forms.TextInput(
                attrs={'class': 'input', 'placeholder': 'مثال: ألواح شمسية'},
            ),
        }


class ProductForm(forms.ModelForm):
    opening_warehouse = forms.ModelChoiceField(
        label='مخزن الرصيد الافتتاحي',
        queryset=Warehouse.objects.filter(is_active=True).select_related('branch'),
        required=False,
        empty_label='بدون رصيد افتتاحي',
        widget=forms.Select(attrs={'class': 'input'}),
    )
    opening_qty = forms.DecimalField(
        label='الكمية الافتتاحية',
        required=False, min_value=Decimal('0.01'),
        max_digits=12, decimal_places=2,
        widget=forms.NumberInput(
            attrs={'class': 'input', 'step': '0.01', 'min': '0.01'},
        ),
    )

    class Meta:
        model = Product
        fields = (
            'code', 'name', 'category', 'unit', 'cost_usd',
            'pricing_mode', 'margin_percent', 'fixed_price_usd',
            'is_active', 'notes',
        )
        widgets = {
            'code': forms.TextInput(
                attrs={'class': 'input', 'placeholder': 'اتركه فارغاً للتوليد التلقائي'},
            ),
            'name': forms.TextInput(attrs={'class': 'input'}),
            'category': forms.Select(attrs={'class': 'input'}),
            'unit': forms.TextInput(attrs={'class': 'input'}),
            'cost_usd': forms.NumberInput(
                attrs={'class': 'input', 'step': '0.01', 'min': '0'},
            ),
            'pricing_mode': forms.Select(attrs={'class': 'input'}),
            'margin_percent': forms.NumberInput(
                attrs={'class': 'input', 'step': '0.01', 'min': '0'},
            ),
            'fixed_price_usd': forms.NumberInput(
                attrs={'class': 'input', 'step': '0.01', 'min': '0'},
            ),
            'is_active': forms.CheckboxInput(attrs={'class': 'check'}),
            'notes': forms.Textarea(attrs={'class': 'input', 'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['code'].required = False
        self.fields['category'].empty_label = 'بدون تصنيف'
        if self.instance.pk:
            # الرصيد الافتتاحي عند الإنشاء فقط
            del self.fields['opening_warehouse']
            del self.fields['opening_qty']

    def clean_code(self):
        code = (self.cleaned_data.get('code') or '').strip()
        if code:
            return code
        next_id = (Product.objects.aggregate(m=Max('pk'))['m'] or 0) + 1
        while True:
            code = f'P-{next_id:04d}'
            if not Product.objects.filter(code=code).exists():
                return code
            next_id += 1

    def clean_cost_usd(self):
        value = self.cleaned_data.get('cost_usd')
        if value is not None and value < 0:
            raise forms.ValidationError('التكلفة لا يمكن أن تكون سالبة.')
        return value

    def clean(self):
        cleaned = super().clean()
        if 'opening_qty' in self.fields:
            qty = cleaned.get('opening_qty')
            warehouse = cleaned.get('opening_warehouse')
            if qty and not warehouse:
                self.add_error('opening_warehouse', 'اختر المخزن للرصيد الافتتاحي.')
            if warehouse and not qty:
                self.add_error('opening_qty', 'أدخل الكمية الافتتاحية.')
        return cleaned