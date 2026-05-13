from django.contrib import admin
from .models import *
from .forms import VendorAdminForm


# Register your models here.
@admin.register(Vendor)
class VendorAdmin(admin.ModelAdmin):
    form = VendorAdminForm
    list_display = "vendor_type", "phone"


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
