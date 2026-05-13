from .models import Vendor


def global_vendor_data(request):
    if request.user.is_authenticated:

        vendors = Vendor.objects.filter(user=request.user)
        context = {
            "vendorx": vendors.first(),
            "foodx": vendors.filter(vendor_type="food").first(),
            "runnerx": vendors.filter(vendor_type="runner").first(),
        }
    else:
        context = {
            "vendorx": None,
            "foodx": Vendor.objects.filter(vendor_type="food").first(),
            "runnerx": None,
        }
    return context
