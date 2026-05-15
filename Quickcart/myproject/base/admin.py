from django.contrib import admin
from .models import *
from .forms import VendorAdminForm
from django.db.models import Sum
from django.utils.html import format_html
from django.utils import timezone


# Register your models here.
def get_financial_summary():
    today = timezone.now().date()
    # --- FOOD ORDERS (paid only) ---
    food_paid = FoodOrder.objects.filter(status="paid", created_at__date=today)
    food_stats = food_paid.aggregate(
        total_collected=Sum("final_cost"),
        total_to_vendor=Sum("total_amount"),
        total_commission=Sum("commission"),
    )

    # --- TASK ORDERS (paid only) ---
    task_paid = TaskOrder.objects.filter(status="paid", created_at__date=today)
    task_stats = task_paid.aggregate(
        total_collected=Sum("final_cost"),
        total_commission=Sum("commission"),
    )

    # Task vendor earning = base_amount + delivery_fee
    task_vendor_totals = task_paid.aggregate(
        base=Sum("base_amount"),
        delivery=Sum("delivery_fee"),
    )
    task_to_vendor = (task_vendor_totals["base"] or 0) + (
        task_vendor_totals["delivery"] or 0
    )

    # --- COMBINED ---
    total_collected = (food_stats["total_collected"] or 0) + (
        task_stats["total_collected"] or 0
    )
    total_our_commission = (food_stats["total_commission"] or 0) + (
        task_stats["total_commission"] or 0
    )
    total_to_vendors = (food_stats["total_to_vendor"] or 0) + task_to_vendor

    return {
        "total_collected": total_collected,
        "total_our_commission": total_our_commission,
        "total_to_vendors": total_to_vendors,
        # Breakdown
        "food_collected": food_stats["total_collected"] or 0,
        "food_commission": food_stats["total_commission"] or 0,
        "food_to_vendor": food_stats["total_to_vendor"] or 0,
        "task_collected": task_stats["total_collected"] or 0,
        "task_commission": task_stats["total_commission"] or 0,
        "task_to_vendor": task_to_vendor,
    }


@admin.register(Vendor)
class VendorAdmin(admin.ModelAdmin):
    form = VendorAdminForm
    list_display = "vendor_type", "phone"

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        # We call your function here
        summary_data = get_financial_summary()
        extra_context["stats"] = summary_data
        return super().changelist_view(request, extra_context=extra_context)


admin.site.register(Customer)
admin.site.register(FoodItem)
admin.site.register(MenuTemplate)
admin.site.register(TemplateItem)
admin.site.register(DailyMenu)
admin.site.register(DailyMenuItem)
admin.site.register(FoodOrder)
admin.site.register(FoodOrderItem)
admin.site.register(RunnerAvailability)
admin.site.register(Restaurant)
admin.site.register(RunnerMenuItem)
admin.site.register(ServiceSource)
admin.site.register(TaskOrder)
admin.site.register(ShoppingItem)
admin.site.register(ParcelDetail)
admin.site.register(Batch)
admin.site.register(BatchOrder)
admin.site.register(Payment)
