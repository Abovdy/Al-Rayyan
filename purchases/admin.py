from django.contrib import admin, messages
from django.core.exceptions import ValidationError

from .models import Purchase, PurchaseItem, Supplier


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ('name', 'phone', 'is_active')
    search_fields = ('name', 'phone')

    def has_module_permission(self, request):
        return request.user.is_superuser


class PurchaseItemInline(admin.TabularInline):
    model = PurchaseItem
    extra = 1
    readonly_fields = ('unit_cost_usd',)

    def _is_draft(self, obj):
        return obj is None or obj.status == Purchase.Status.DRAFT

    def has_add_permission(self, request, obj=None):
        return self._is_draft(obj)

    def has_change_permission(self, request, obj=None):
        return self._is_draft(obj)

    def has_delete_permission(self, request, obj=None):
        return self._is_draft(obj)


@admin.register(Purchase)
class PurchaseAdmin(admin.ModelAdmin):
    list_display = (
        'reference', 'date', 'supplier', 'warehouse',
        'currency', 'show_total', 'status',
    )
    list_filter = ('status', 'currency', 'warehouse', 'supplier')
    search_fields = ('supplier__name', 'supplier_invoice_no')
    date_hierarchy = 'date'
    inlines = [PurchaseItemInline]
    actions = ['action_confirm', 'action_cancel']
    readonly_fields = ('status', 'created_at', 'confirmed_at')

    def has_module_permission(self, request):
        return request.user.is_superuser

    @admin.display(description='الإجمالي')
    def show_total(self, obj):
        return f'{obj.total:,.2f} {obj.currency}'

    def has_change_permission(self, request, obj=None):
        base = super().has_change_permission(request, obj)
        # الفاتورة المعتمدة أو الملغاة للعرض فقط
        if obj is not None and obj.status != Purchase.Status.DRAFT:
            return False
        return base

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def _run(self, request, queryset, method_name, ok_message):
        for purchase in queryset:
            try:
                getattr(purchase, method_name)(request.user)
                self.message_user(
                    request, f'{purchase.reference}: {ok_message}',
                    messages.SUCCESS,
                )
            except ValidationError as e:
                self.message_user(
                    request, ' '.join(e.messages), messages.ERROR,
                )

    @admin.action(description='اعتماد الفواتير المحددة (إدخال البضاعة للمخزن)')
    def action_confirm(self, request, queryset):
        self._run(request, queryset, 'confirm', 'تم الاعتماد')

    @admin.action(description='إلغاء المسودات المحددة')
    def action_cancel(self, request, queryset):
        self._run(request, queryset, 'cancel', 'تم الإلغاء')