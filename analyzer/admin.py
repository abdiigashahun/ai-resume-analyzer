from django.contrib import admin

from .models import DailyAnalysisUsage


@admin.register(DailyAnalysisUsage)
class DailyAnalysisUsageAdmin(admin.ModelAdmin):
    list_display = ("ip_hash", "usage_date", "count", "updated_at")
    list_filter = ("usage_date",)
    readonly_fields = ("ip_hash", "usage_date", "count", "updated_at")
