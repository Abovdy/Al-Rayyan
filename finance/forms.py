from django import forms
from django.utils import timezone

from core.models import Branch

from .models import Expense, ExpenseCategory


class ExpenseForm(forms.ModelForm):
    class Meta:
        model = Expense
        fields = (
            'category', 'branch', 'date', 'description', 'amount', 'currency',
        )
        widgets = {
            'category': forms.Select(attrs={'class': 'input'}),
            'branch': forms.Select(attrs={'class': 'input'}),
            'date': forms.DateInput(
                attrs={'class': 'input', 'type': 'date'}, format='%Y-%m-%d',
            ),
            'description': forms.TextInput(
                attrs={'class': 'input', 'placeholder': 'مثال: أجرة نقل بضاعة'},
            ),
            'amount': forms.NumberInput(
                attrs={'class': 'input', 'step': '0.01', 'min': '0.01'},
            ),
            'currency': forms.Select(attrs={'class': 'input'}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields['category'].queryset = ExpenseCategory.objects.all()
        self.fields['category'].empty_label = 'اختر التصنيف'
        if user.is_superuser:
            self.fields['branch'].queryset = Branch.objects.filter(is_active=True)
            self.fields['branch'].empty_label = None
        else:
            # فرع الموظف يتحدد من ملفو
            del self.fields['branch']

    def clean_date(self):
        value = self.cleaned_data['date']
        if not self.user.is_superuser and value > timezone.localdate():
            raise forms.ValidationError('لا يمكن تسجيل منصرف بتاريخ مستقبلي.')
        return value