from django.contrib import admin

from .models import Enquiry, SaleEntry


@admin.register(SaleEntry)
class SaleEntryAdmin(admin.ModelAdmin):
    list_display = ['id', 'date', 'product', 'partner', 'buyer', 'channel', 'qty_kg', 'rate_per_kg', 'commission_pct']
    list_filter = ['channel', 'product', 'partner']
    date_hierarchy = 'date'


@admin.register(Enquiry)
class EnquiryAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'product', 'quantity', 'destination', 'contact', 'language']
    search_fields = ['product', 'destination', 'contact']
