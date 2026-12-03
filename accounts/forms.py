from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError
from django.db import transaction

from core.models import Branch, Warehouse

from .models import UserProfile

User = get_user_model()

ROLE_CHOICES = [('employee', 'موظف'), ('manager', 'مدير')]


class UserForm(forms.Form):
    username = forms.CharField(
        label='اسم المستخدم', max_length=150,
        validators=[UnicodeUsernameValidator()],
        widget=forms.TextInput(
            attrs={'class': 'input', 'autocomplete': 'off', 'autofocus': True},
        ),
    )
    full_name = forms.CharField(
        label='الاسم الكامل', max_length=150,
        widget=forms.TextInput(attrs={'class': 'input'}),
    )
    role = forms.ChoiceField(
        label='الدور', choices=ROLE_CHOICES,
        widget=forms.Select(attrs={'class': 'input'}),
    )
    branch = forms.ModelChoiceField(
        label='الفرع', required=False, empty_label='اختر الفرع',
        queryset=Branch.objects.filter(is_active=True),
        widget=forms.Select(attrs={'class': 'input'}),
    )
    warehouses = forms.ModelMultipleChoiceField(
        label='المخازن المسموحة', required=False,
        queryset=Warehouse.objects.filter(is_active=True).select_related('branch'),
        widget=forms.CheckboxSelectMultiple,
    )
    phone = forms.CharField(
        label='الهاتف', required=False, max_length=30,
        widget=forms.TextInput(attrs={'class': 'input'}),
    )
    is_active = forms.BooleanField(
        label='حساب نشط', required=False,
        widget=forms.CheckboxInput(attrs={'class': 'check'}),
    )
    password1 = forms.CharField(
        label='كلمة السر', required=False,
        widget=forms.PasswordInput(
            attrs={'class': 'input', 'autocomplete': 'new-password'},
        ),
    )
    password2 = forms.CharField(
        label='تأكيد كلمة السر', required=False,
        widget=forms.PasswordInput(
            attrs={'class': 'input', 'autocomplete': 'new-password'},
        ),
    )

    def __init__(self, *args, instance=None, actor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance = instance
        self.actor = actor

        if instance is not None:
            profile = getattr(instance, 'profile', None)
            self.initial.update({
                'username': instance.username,
                'full_name': instance.get_full_name() or '',
                'role': 'manager' if instance.is_superuser else 'employee',
                'is_active': instance.is_active,
                'branch': profile.branch_id if profile else None,
                'phone': profile.phone if profile else '',
                'warehouses': (
                    list(profile.warehouses.values_list('pk', flat=True))
                    if profile else []
                ),
            })
            if actor is not None and instance.pk == actor.pk:
                # لا يغيّر المدير دور حسابو ولا يوقفو
                self.fields['role'].disabled = True
                self.fields['is_active'].disabled = True
        else:
            self.initial.setdefault('role', 'employee')
            self.initial.setdefault('is_active', True)

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        clash = User.objects.filter(username__iexact=username)
        if self.instance is not None:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise ValidationError('اسم المستخدم مستخدم من قبل.')
        return username

    def clean_full_name(self):
        return ' '.join(self.cleaned_data['full_name'].split())

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get('role')
        branch = cleaned.get('branch')
        warehouses = cleaned.get('warehouses')

        if role == 'employee':
            if not branch:
                self.add_error('branch', 'اختر فرع الموظف.')
            if not warehouses:
                self.add_error('warehouses', 'اختر مخزناً واحداً على الأقل.')
            elif branch and any(w.branch_id != branch.pk for w in warehouses):
                self.add_error(
                    'warehouses', 'كل المخازن لازم تتبع الفرع المختار.',
                )

        p1 = cleaned.get('password1') or ''
        p2 = cleaned.get('password2') or ''
        if self.instance is None and not p1:
            self.add_error('password1', 'كلمة السر مطلوبة للمستخدم الجديد.')
        if p1 or p2:
            if p1 != p2:
                self.add_error('password2', 'كلمتا السر غير متطابقتين.')
            else:
                try:
                    validate_password(p1, user=self.instance)
                except ValidationError as e:
                    self.add_error('password1', e)

        if self.instance is not None and self.instance.is_superuser:
            demoting = role == 'employee' or not cleaned.get('is_active', True)
            others = (
                User.objects.filter(is_superuser=True, is_active=True)
                .exclude(pk=self.instance.pk)
            )
            if demoting and not others.exists():
                raise ValidationError(
                    'لازم يفضل مدير نشط واحد على الأقل في النظام.'
                )
        return cleaned

    @transaction.atomic
    def save(self):
        data = self.cleaned_data
        user = self.instance or User()
        user.username = data['username']
        user.first_name = data['full_name']
        user.last_name = ''
        manager = data['role'] == 'manager'
        user.is_superuser = manager
        user.is_staff = manager
        user.is_active = data['is_active']
        if data['password1']:
            user.set_password(data['password1'])
        user.save()

        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.branch = data['branch']
        profile.phone = data['phone']
        profile.save()
        profile.warehouses.set(data['warehouses'])
        return user