from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError


class ReturnForm(forms.Form):
    date = forms.DateField(
        label='التاريخ',
        widget=forms.DateInput(
            attrs={'class': 'input', 'type': 'date'}, format='%Y-%m-%d',
        ),
    )
    note = forms.CharField(
        label='سبب الإرجاع', required=False, max_length=200,
        widget=forms.TextInput(
            attrs={'class': 'input', 'placeholder': 'سبب الإرجاع (اختياري)'},
        ),
    )

    def __init__(self, *args, lines, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.lines = lines
        if not user.is_superuser:
            # الموظف لا يغيّر تاريخ المستند
            self.fields['date'].disabled = True
        for line in lines:
            self.fields[f"qty_{line['item'].pk}"] = forms.DecimalField(
                required=False, min_value=Decimal('0'),
                max_digits=12, decimal_places=2,
                widget=forms.NumberInput(attrs={
                    'class': 'input ret-qty', 'step': '0.01', 'min': '0',
                    'max': str(line['remaining']),
                }),
            )

    def clean(self):
        cleaned = super().clean()
        total = Decimal('0')
        for line in self.lines:
            name = f"qty_{line['item'].pk}"
            qty = cleaned.get(name)
            if qty is None:
                continue
            if qty > line['remaining']:
                self.add_error(
                    name, f"المتاح للإرجاع {line['remaining']:,.2f} فقط.",
                )
            total += qty
        if total <= 0 and not self.errors:
            raise ValidationError('أدخل كمية مرتجعة لمنتج واحد على الأقل.')
        return cleaned