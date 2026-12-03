from django.contrib import admin
from .models import Category, Product


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name',)
    search_fields = ('name',)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        'code', 'name', 'category', 'cost_usd',
        'pricing_mode', 'show_price_usd', 'show_price_sdg', 'is_active',
    )
    list_filter = ('category', 'pricing_mode', 'is_active')
    search_fields = ('code', 'name')

    @admin.display(description='سعر البيع $')
    def show_price_usd(self, obj):
        return obj.price_usd

    @admin.display(description='سعر البيع بالجنيه')
    def show_price_sdg(self, obj):
        return obj.price_sdg