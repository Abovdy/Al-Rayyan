from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from .models import ExchangeRate

BIG_CHANGE = Decimal('0.25')


class ExchangeRateForm(forms.ModelForm):
    confirm_big = forms.BooleanField(
        required=False,
        label='أؤكد أن الرقم صحيح (مطلوب لو التغيير أكبر من 25%)',
        widget=forms.CheckboxInput(attrs={'class': 'check'}),
    )

    class Meta:
        model = ExchangeRate
        fields = ('rate', 'note')
        widgets = {
            'rate': forms.NumberInput(attrs={
                'class': 'input', 'step': '0.01', 'min': '0.01',
                'autofocus': True,
            }),
            'note': forms.TextInput(
                attrs={'class': 'input', 'placeholder': 'ملاحظة (اختياري)'},
            ),
        }

    def clean_rate(self):
        rate = self.cleaned_data['rate']
        if rate <= 0:
            raise ValidationError('سعر الصرف لازم يكون أكبر من صفر.')
        return rate

    def clean(self):
        cleaned = super().clean()
        rate = cleaned.get('rate')
        current = ExchangeRate.current()
        if rate and current and current.rate:
            if rate == current.rate:
                self.add_error('rate', 'هذا هو سعر الصرف الحالي نفسو.')
            else:
                change = abs(rate - current.rate) / current.rate
                if change > BIG_CHANGE and not cleaned.get('confirm_big'):
                    self.add_error(
                        'confirm_big',
                        f'التغيير {change * 100:,.1f}% عن السعر الحالي. '
                        'علّم على خانة التأكيد لو الرقم صحيح.',
                    )
        return cleaned