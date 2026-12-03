from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.urls import path, reverse
from django.utils.html import format_html

from accounts.models import get_user_warehouses

from .models import (
    Customer, Quotation, QuotationItem, SalesInvoice, SalesInvoiceItem,
    SalesReturn, SalesReturnItem,
)
from .printing import invoice_response, quotation_response


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ('name', 'phone', 'is_active')
    search_fields = ('name', 'phone')


# ------------------------------------------------------------
# فواتير البيع
# ------------------------------------------------------------
class SalesInvoiceItemInline(admin.TabularInline):
    model = SalesInvoiceItem
    extra = 1

    def get_fields(self, request, obj=None):
        fields = ['product', 'quantity', 'show_current_price', 'unit_price_usd']
        if request.user.is_superuser:
            fields.append('unit_cost_usd')
        return fields

    def get_readonly_fields(self, request, obj=None):
        fields = ['show_current_price']
        if request.user.is_superuser:
            fields.append('unit_cost_usd')
        else:
            # الموظف لا يعدّل السعر ولا يرى التكلفة
            fields.append('unit_price_usd')
        return fields

    @admin.display(description='السعر الحالي $')
    def show_current_price(self, obj):
        return obj.effective_price_usd if obj and obj.pk else '-'

    def _can_edit(self, request, invoice):
        if invoice is None:
            return True
        if invoice.status != SalesInvoice.Status.DRAFT:
            return False
        return get_user_warehouses(request.user).filter(
            pk=invoice.warehouse_id
        ).exists()

    def has_add_permission(self, request, obj=None):
        return super().has_add_permission(request, obj) and self._can_edit(request, obj)

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and self._can_edit(request, obj)

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and self._can_edit(request, obj)


@admin.register(SalesInvoice)
class SalesInvoiceAdmin(admin.ModelAdmin):
    list_display = (
        'reference', 'date', 'customer', 'warehouse',
        'show_total_usd', 'show_total_sdg', 'status', 'print_link',
    )
    list_filter = ('status', 'warehouse', 'date')
    search_fields = ('customer__name', 'id')
    date_hierarchy = 'date'
    inlines = [SalesInvoiceItemInline]
    actions = ['action_confirm', 'action_cancel']
    readonly_fields = (
        'status', 'exchange_rate', 'created_at', 'confirmed_at',
        'show_total_usd', 'show_total_sdg', 'print_link',
    )

    # ----- الطباعة -----
    def get_urls(self):
        custom = [
            path(
                '<int:pk>/pdf/',
                self.admin_site.admin_view(self.print_pdf),
                name='sales_salesinvoice_pdf',
            ),
        ]
        return custom + super().get_urls()

    def print_pdf(self, request, pk):
        invoice = self.get_queryset(request).filter(pk=pk).first()
        if invoice is None or not self.has_view_permission(request, invoice):
            raise Http404
        return invoice_response(invoice)

    @admin.display(description='طباعة')
    def print_link(self, obj):
        if not obj or not obj.pk:
            return '-'
        url = reverse('admin:sales_salesinvoice_pdf', args=[obj.pk])
        return format_html('<a href="{}" target="_blank">طباعة PDF</a>', url)

    @admin.display(description='الإجمالي $')
    def show_total_usd(self, obj):
        return f'{obj.total_usd:,.2f}' if obj and obj.pk else '-'

    @admin.display(description='الإجمالي بالجنيه')
    def show_total_sdg(self, obj):
        if not obj or not obj.pk or obj.total_sdg is None:
            return '-'
        return f'{obj.total_sdg:,.2f}'

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.filter(warehouse__in=get_user_warehouses(request.user))

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'warehouse':
            kwargs['queryset'] = get_user_warehouses(request.user)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        base = self.readonly_fields
        if obj:
            return base + ('warehouse',)
        return base

    def has_change_permission(self, request, obj=None):
        base = super().has_change_permission(request, obj)
        if obj is not None and obj.status != SalesInvoice.Status.DRAFT:
            return False
        return base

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
        for invoice in queryset:
            if invoice.warehouse_id not in mine:
                self.message_user(
                    request,
                    f'{invoice.reference}: ليس لديك صلاحية على هذه الفاتورة.',
                    messages.ERROR,
                )
                continue
            try:
                getattr(invoice, method_name)(request.user)
                self.message_user(
                    request, f'{invoice.reference}: {ok_message}',
                    messages.SUCCESS,
                )
            except ValidationError as e:
                self.message_user(
                    request, ' '.join(e.messages), messages.ERROR,
                )

    @admin.action(description='اعتماد الفواتير المحددة')
    def action_confirm(self, request, queryset):
        self._run(request, queryset, 'confirm', 'تم الاعتماد')

    @admin.action(description='إلغاء المسودات المحددة')
    def action_cancel(self, request, queryset):
        self._run(request, queryset, 'cancel', 'تم الإلغاء')


# ------------------------------------------------------------
# عروض الأسعار
# ------------------------------------------------------------
class QuotationItemInline(admin.TabularInline):
    model = QuotationItem
    extra = 1

    def get_fields(self, request, obj=None):
        return ['product', 'quantity', 'show_current_price', 'unit_price_usd']

    def get_readonly_fields(self, request, obj=None):
        fields = ['show_current_price']
        if not request.user.is_superuser:
            fields.append('unit_price_usd')
        return fields

    @admin.display(description='السعر الحالي $')
    def show_current_price(self, obj):
        return obj.effective_price_usd if obj and obj.pk else '-'

    def _can_edit(self, request, quotation):
        if quotation is None:
            return True
        if quotation.status != Quotation.Status.DRAFT:
            return False
        return get_user_warehouses(request.user).filter(
            pk=quotation.warehouse_id
        ).exists()

    def has_add_permission(self, request, obj=None):
        return super().has_add_permission(request, obj) and self._can_edit(request, obj)

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and self._can_edit(request, obj)

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and self._can_edit(request, obj)


@admin.register(Quotation)
class QuotationAdmin(admin.ModelAdmin):
    list_display = (
        'reference', 'date', 'customer', 'warehouse',
        'show_total_usd', 'show_total_sdg', 'valid_until', 'status',
        'print_link',
    )
    list_filter = ('status', 'warehouse', 'date')
    search_fields = ('customer__name', 'id')
    date_hierarchy = 'date'
    inlines = [QuotationItemInline]
    actions = ['action_issue', 'action_convert', 'action_cancel']
    readonly_fields = (
        'status', 'exchange_rate', 'invoice', 'created_at',
        'show_total_usd', 'show_total_sdg', 'print_link',
    )

    # ----- الطباعة -----
    def get_urls(self):
        custom = [
            path(
                '<int:pk>/pdf/',
                self.admin_site.admin_view(self.print_pdf),
                name='sales_quotation_pdf',
            ),
        ]
        return custom + super().get_urls()

    def print_pdf(self, request, pk):
        quotation = self.get_queryset(request).filter(pk=pk).first()
        if quotation is None or not self.has_view_permission(request, quotation):
            raise Http404
        return quotation_response(quotation)

    @admin.display(description='طباعة')
    def print_link(self, obj):
        if not obj or not obj.pk:
            return '-'
        url = reverse('admin:sales_quotation_pdf', args=[obj.pk])
        return format_html('<a href="{}" target="_blank">طباعة PDF</a>', url)

    @admin.display(description='الإجمالي $')
    def show_total_usd(self, obj):
        return f'{obj.total_usd:,.2f}' if obj and obj.pk else '-'

    @admin.display(description='الإجمالي بالجنيه')
    def show_total_sdg(self, obj):
        if not obj or not obj.pk or obj.total_sdg is None:
            return '-'
        return f'{obj.total_sdg:,.2f}'

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.filter(warehouse__in=get_user_warehouses(request.user))

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'warehouse':
            kwargs['queryset'] = get_user_warehouses(request.user)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        base = self.readonly_fields
        if obj:
            return base + ('warehouse',)
        return base

    def has_change_permission(self, request, obj=None):
        base = super().has_change_permission(request, obj)
        if obj is not None and obj.status != Quotation.Status.DRAFT:
            return False
        return base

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
        for quotation in queryset:
            if quotation.warehouse_id not in mine:
                self.message_user(
                    request,
                    f'{quotation.reference}: ليس لديك صلاحية على هذا العرض.',
                    messages.ERROR,
                )
                continue
            try:
                result = getattr(quotation, method_name)(request.user)
                text = f'{quotation.reference}: {ok_message}'
                if method_name == 'convert_to_invoice' and result:
                    text += f' ({result.reference})'
                self.message_user(request, text, messages.SUCCESS)
            except ValidationError as e:
                self.message_user(
                    request, ' '.join(e.messages), messages.ERROR,
                )

    @admin.action(description='إصدار العروض المحددة (تثبيت الأسعار)')
    def action_issue(self, request, queryset):
        self._run(request, queryset, 'issue', 'تم الإصدار')

    @admin.action(description='تحويل العروض الصادرة إلى فواتير بيع')
    def action_convert(self, request, queryset):
        self._run(request, queryset, 'convert_to_invoice', 'تم التحويل لفاتورة')

    @admin.action(description='إلغاء العروض المحددة')
    def action_cancel(self, request, queryset):
        self._run(request, queryset, 'cancel', 'تم الإلغاء')


# ------------------------------------------------------------
# المرتجعات
# ------------------------------------------------------------
class SalesReturnItemInline(admin.TabularInline):
    model = SalesReturnItem
    extra = 1

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'invoice_item':
            kwargs['queryset'] = SalesInvoiceItem.objects.filter(
                invoice__status=SalesInvoice.Status.CONFIRMED,
                invoice__warehouse__in=get_user_warehouses(request.user),
            ).select_related('invoice', 'product')
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def _can_edit(self, request, sales_return):
        if sales_return is None:
            return True
        return sales_return.status == SalesReturn.Status.DRAFT

    def has_add_permission(self, request, obj=None):
        return super().has_add_permission(request, obj) and self._can_edit(request, obj)

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and self._can_edit(request, obj)

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and self._can_edit(request, obj)


@admin.register(SalesReturn)
class SalesReturnAdmin(admin.ModelAdmin):
    list_display = (
        'reference', 'date', 'invoice', 'show_refund_usd',
        'show_refund_sdg', 'status',
    )
    list_filter = ('status', 'date')
    search_fields = ('invoice__customer__name', 'id')
    date_hierarchy = 'date'
    inlines = [SalesReturnItemInline]
    actions = ['action_confirm', 'action_cancel']
    readonly_fields = (
        'status', 'created_at', 'confirmed_at',
        'show_refund_usd', 'show_refund_sdg',
    )

    @admin.display(description='قيمة المرتجع $')
    def show_refund_usd(self, obj):
        return f'{obj.refund_usd:,.2f}' if obj and obj.pk else '-'

    @admin.display(description='قيمة المرتجع بالجنيه')
    def show_refund_sdg(self, obj):
        if not obj or not obj.pk or obj.refund_sdg is None:
            return '-'
        return f'{obj.refund_sdg:,.2f}'

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.filter(
            invoice__warehouse__in=get_user_warehouses(request.user)
        )

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'invoice':
            kwargs['queryset'] = SalesInvoice.objects.filter(
                status=SalesInvoice.Status.CONFIRMED,
                warehouse__in=get_user_warehouses(request.user),
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        base = self.readonly_fields
        if obj:
            return base + ('invoice',)
        return base

    def has_change_permission(self, request, obj=None):
        base = super().has_change_permission(request, obj)
        if obj is not None and obj.status != SalesReturn.Status.DRAFT:
            return False
        return base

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
        for sales_return in queryset.select_related('invoice'):
            if sales_return.invoice.warehouse_id not in mine:
                self.message_user(
                    request,
                    f'{sales_return.reference}: ليس لديك صلاحية على هذا المرتجع.',
                    messages.ERROR,
                )
                continue
            try:
                getattr(sales_return, method_name)(request.user)
                self.message_user(
                    request, f'{sales_return.reference}: {ok_message}',
                    messages.SUCCESS,
                )
            except ValidationError as e:
                self.message_user(
                    request, ' '.join(e.messages), messages.ERROR,
                )

    @admin.action(description='اعتماد المرتجعات المحددة (إرجاع البضاعة للمخزن)')
    def action_confirm(self, request, queryset):
        self._run(request, queryset, 'confirm', 'تم الاعتماد')

    @admin.action(description='إلغاء المسودات المحددة')
    def action_cancel(self, request, queryset):
        self._run(request, queryset, 'cancel', 'تم الإلغاء')