from django.contrib import admin

from trips.models import Trip


@admin.register(Trip)
class TripAdmin(admin.ModelAdmin):
    list_display = ("id", "__str__", "load_weight_lb", "sample_interval_mi", "created_at")
    readonly_fields = ("id", "created_at")
    ordering = ("-created_at",)
