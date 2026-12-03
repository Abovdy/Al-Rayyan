from django import forms
from django.core.exceptions import ValidationError

from .models import Customer


class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = ('name', 'phone', 'address', 'is_active')
        widgets = {
            'name': forms.TextInput(attrs={'class': 'input', 'autofocus': True}),
            'phone': forms.TextInput(
                attrs={'class': 'input', 'placeholder': 'مثال: 0912345678'},
            ),
            'address': forms.TextInput(attrs={'class': 'input'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'check'}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        if not user.is_superuser:
            # إيقاف العميل للمدير فقط
            del self.fields['is_active']

    def clean_name(self):
        return ' '.join(self.cleaned_data['name'].split())

    def clean_phone(self):
        phone = (self.cleaned_data.get('phone') or '').strip()
        if phone:
            clash = Customer.objects.filter(phone=phone)
            if self.instance.pk:
                clash = clash.exclude(pk=self.instance.pk)
            other = clash.first()
            if other:
                raise ValidationError(
                    f'يوجد عميل مسجل بنفس رقم الهاتف: {other.name}.'
                )
        return phone