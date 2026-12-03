from django import forms
from django.core.exceptions import ValidationError

from .models import Branch, Warehouse


class BranchForm(forms.ModelForm):
    class Meta:
        model = Branch
        fields = ('name', 'address', 'phone')
        widgets = {
            'name': forms.TextInput(attrs={'class': 'input', 'autofocus': True}),
            'address': forms.TextInput(attrs={'class': 'input'}),
            'phone': forms.TextInput(attrs={'class': 'input'}),
        }

    def clean_name(self):
        name = ' '.join(self.cleaned_data['name'].split())
        clash = Branch.objects.filter(name__iexact=name)
        if self.instance.pk:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise ValidationError('يوجد فرع بنفس الاسم.')
        return name


class WarehouseForm(forms.ModelForm):
    class Meta:
        model = Warehouse
        fields = ('name',)
        widgets = {
            'name': forms.TextInput(attrs={'class': 'input', 'autofocus': True}),
        }

    def __init__(self, *args, branch, **kwargs):
        super().__init__(*args, **kwargs)
        self.branch = branch

    def clean_name(self):
        name = ' '.join(self.cleaned_data['name'].split())
        clash = Warehouse.objects.filter(branch=self.branch, name__iexact=name)
        if self.instance.pk:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise ValidationError('يوجد مخزن بنفس الاسم في هذا الفرع.')
        return name