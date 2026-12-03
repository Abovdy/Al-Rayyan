from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError

from core.models import Branch

from .models import Expense, ExpenseCategory


def get_user_branch(user):
    """فرع الموظف من ملفو (المدير يرى كل الفروع)"""
    profile = getattr(user, 'profile', None)
    return profile.branch if profile else None


@admin.register(ExpenseCategory)
class ExpenseCategoryAdmin(admin.ModelAdmin):
    list_display = ('name',)
    search_fields = ('name',)


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = (
        'reference', 'date', 'category', 'branch', 'description',
        'show_amount', 'show_usd', 'show_sdg', 'status',
    )
    list_filter = ('branch', 'category', 'status', 'currency', 'date')
    search_fields = ('description',)
    date_hierarchy = 'date'
    actions = ['action_cancel']
    readonly_fields = (
        'status', 'exchange_rate', 'created_at', 'show_usd', 'show_sdg',
    )

    @admin.display(description='المبلغ')
    def show_amount(self, obj):
        return f'{obj.amount:,.2f} {obj.currency}'

    @admin.display(description='بالدولار')
    def show_usd(self, obj):
        if not obj or not obj.pk or obj.amount_usd is None:
            return '-'
        return f'{obj.amount_usd:,.2f}'

    @admin.display(description='بالجنيه')
    def show_sdg(self, obj):
        if not obj or not obj.pk or obj.amount_sdg is None:
            return '-'
        return f'{obj.amount_sdg:,.2f}'

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        branch = get_user_branch(request.user)
        if branch is None:
            return qs.none()
        return qs.filter(branch=branch)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'branch' and not request.user.is_superuser:
            branch = get_user_branch(request.user)
            kwargs['queryset'] = (
                Branch.objects.filter(pk=branch.pk) if branch
                else Branch.objects.none()
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        base = self.readonly_fields
        if obj:
            return base + ('branch', 'currency')
        return base

    def has_change_permission(self, request, obj=None):
        base = super().has_change_permission(request, obj)
        # المنصرف الملغي للعرض فقط
        if obj is not None and obj.status != Expense.Status.ACTIVE:
            return False
        return base

    def has_delete_permission(self, request, obj=None):
        return False

    def has_cancel_permission(self, request):
        return request.user.is_superuser

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
            if not request.user.is_superuser:
                branch = get_user_branch(request.user)
                if branch is None or obj.branch_id != branch.pk:
                    raise PermissionDenied('لا يمكنك التسجيل على هذا الفرع.')
        super().save_model(request, obj, form, change)

    @admin.action(
        description='إلغاء المنصرفات المحددة', permissions=['cancel'],
    )
    def action_cancel(self, request, queryset):
        for expense in queryset:
            try:
                expense.cancel(request.user)
                self.message_user(
                    request, f'{expense.reference}: تم الإلغاء',
                    messages.SUCCESS,
                )
            except ValidationError as e:
                self.message_user(
                    request, f'{expense.reference}: ' + ' '.join(e.messages),
                    messages.ERROR,
                )