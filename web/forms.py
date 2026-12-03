from django import forms

from .models import CompanySettings


class CompanyForm(forms.ModelForm):
    class Meta:
        model = CompanySettings
        fields = (
            'name', 'phone', 'phone2', 'email', 'address',
            'commercial_register', 'invoice_note',
        )
        widgets = {
            'name': forms.TextInput(attrs={'class': 'input', 'autofocus': True}),
            'phone': forms.TextInput(attrs={'class': 'input'}),
            'phone2': forms.TextInput(attrs={'class': 'input'}),
            'email': forms.EmailInput(attrs={'class': 'input'}),
            'address': forms.TextInput(attrs={'class': 'input'}),
            'commercial_register': forms.TextInput(attrs={'class': 'input'}),
            'invoice_note': forms.TextInput(attrs={
                'class': 'input',
                'placeholder': 'مثال: البضاعة المباعة لا ترد ولا تستبدل بعد 7 أيام',
            }),
        }

    def clean_name(self):
        name = ' '.join(self.cleaned_data['name'].split())
        if not name:
            raise forms.ValidationError('اسم المنشأة مطلوب.')
        return name