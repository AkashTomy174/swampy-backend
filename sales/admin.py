from django.contrib import admin

from .models import Enquiry, SaleEntry


@admin.register(SaleEntry)
class SaleEntryAdmin(admin.ModelAdmin):
    list_display = ['id', 'date', 'product', 'partner', 'buyer', 'channel', 'qty_kg', 'rate_per_kg']
    list_filter = ['channel', 'product', 'partner']
    date_hierarchy = 'date'


admin.site.register(Enquiry)
