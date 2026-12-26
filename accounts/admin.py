from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as Base

from .models import ActivityLog, PartnerProfile, User


@admin.register(User)
class UserAdmin(Base):
    ordering = ['email']
    list_display = ['email', 'role', 'is_active', 'is_staff']
    fieldsets = ((None, {'fields': ('email', 'password', 'role')}), ('Status', {'fields': ('is_active', 'is_staff', 'is_superuser')}))
    add_fieldsets = ((None, {'classes': ('wide',), 'fields': ('email', 'role', 'password1', 'password2')}),)


admin.site.register(PartnerProfile)
admin.site.register(ActivityLog)
