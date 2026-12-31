from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as Base

from .models import ActivityLog, PartnerProfile, User


@admin.register(User)
class UserAdmin(Base):
    ordering = ['email']
    list_display = ['email', 'role', 'is_active', 'is_staff']
    fieldsets = ((None, {'fields': ('email', 'password', 'role')}), ('Status', {'fields': ('is_active', 'is_staff', 'is_superuser')}))
    add_fieldsets = ((None, {'classes': ('wide',), 'fields': ('email', 'role', 'password1', 'password2')}),)


@admin.register(PartnerProfile)
class PartnerProfileAdmin(admin.ModelAdmin):
    list_display = ['company', 'contact', 'status', 'enabled', 'commission_pct']

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        obj.sync_user()  # the login follows the status


admin.site.register(ActivityLog)
