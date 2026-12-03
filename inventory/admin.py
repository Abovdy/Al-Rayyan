from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db.models import Q

from accounts.models import get_user_warehouses
from core.models import Warehouse

from .models import StockMovement, StockTransfer, StockTransferItem


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = (
        'date', 'product', 'warehouse',
        'movement_type', 'quantity', 'reference',
    )
    list_filter = ('warehouse', 'movement_type', 'product')
    search_fields = ('product__name', 'product__code', 'reference')
    date_hierarchy = 'date'

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.filter(warehouse__in=get_user_warehouses(request.user))

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == 'movement_type':
            allowed = ('opening', 'adjustment')
            kwargs['choices'] = [
                (v, l) for v, l in StockMovement.MovementType.choices
                if v in allowed
            ]
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    # الرصيد الافتتاحي والتسوية للمدير فقط
    def has_add_permission(self, request):
        return request.user.is_superuser

    # الدفتر لا يُعدَّل ولا يُحذف
    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class StockTransferItemInline(admin.TabularInline):
    model = StockTransferItem
    extra = 1

    def _can_edit(self, request, transfer):
        if transfer is None:
            return True
        if transfer.status != StockTransfer.Status.DRAFT:
            return False
        return get_user_warehouses(request.user).filter(
            pk=transfer.from_warehouse_id
        ).exists()

    def has_add_permission(self, request, obj=None):
        return super().has_add_permission(request, obj) and self._can_edit(request, obj)

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and self._can_edit(request, obj)

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and self._can_edit(request, obj)


@admin.register(StockTransfer)
class StockTransferAdmin(admin.ModelAdmin):
    list_display = (
        'reference', 'from_warehouse', 'to_warehouse',
        'status', 'is_loan', 'loan_returned', 'created_at',
    )
    list_filter = ('status', 'is_loan', 'loan_returned')
    inlines = [StockTransferItemInline]
    actions = ['action_send', 'action_receive', 'action_cancel']

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        mine = get_user_warehouses(request.user)
        return qs.filter(
            Q(from_warehouse__in=mine) | Q(to_warehouse__in=mine)
        ).distinct()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'from_warehouse':
            kwargs['queryset'] = get_user_warehouses(request.user)
        elif db_field.name == 'to_warehouse':
            kwargs['queryset'] = Warehouse.objects.filter(is_active=True)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        base = ('status', 'created_at', 'sent_at', 'received_at')
        if obj:
            return base + ('from_warehouse', 'to_warehouse')
        return base

    def has_change_permission(self, request, obj=None):
        base = super().has_change_permission(request, obj)
        if not base or obj is None:
            return base
        # التعديل فقط من المخزن المرسِل
        return get_user_warehouses(request.user).filter(
            pk=obj.from_warehouse_id
        ).exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def _run(self, request, queryset, method_name, ok_message):
        mine = set(
            get_user_warehouses(request.user).values_list('pk', flat=True)
        )
        for transfer in queryset:
            # الإرسال والإلغاء من المخزن المرسِل، والاستلام للمخزن المستلِم
            side = (
                transfer.to_warehouse_id if method_name == 'receive'
                else transfer.from_warehouse_id
            )
            if side not in mine:
                self.message_user(
                    request,
                    f'{transfer.reference}: ليس لديك صلاحية على هذا التحويل.',
                    messages.ERROR,
                )
                continue
            try:
                getattr(transfer, method_name)(request.user)
                self.message_user(
                    request, f'{transfer.reference}: {ok_message}',
                    messages.SUCCESS,
                )
            except ValidationError as e:
                self.message_user(
                    request, ' '.join(e.messages), messages.ERROR,
                )

    @admin.action(description='إرسال التحويلات المحددة')
    def action_send(self, request, queryset):
        self._run(request, queryset, 'send', 'تم الإرسال')

    @admin.action(description='تأكيد استلام التحويلات المحددة')
    def action_receive(self, request, queryset):
        self._run(request, queryset, 'receive', 'تم الاستلام')

    @admin.action(description='إلغاء التحويلات المحددة')
    def action_cancel(self, request, queryset):
        self._run(request, queryset, 'cancel', 'تم الإلغاء')