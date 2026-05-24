from .models import *
from django import forms
from django.contrib.auth.forms import AuthenticationForm


class VendorAdminForm(forms.ModelForm):
    username = forms.CharField()
    password = forms.CharField(widget=forms.PasswordInput)

    class Meta:
        model = Vendor
        fields = ["phone", "vendor_type", "till_number"]

    def save(self, commit=True):
        user = User.objects.create_user(
            username=self.cleaned_data["username"],
            password=self.cleaned_data["password"],
        )
        vendor = super().save(commit=False)
        vendor.user = user
        if commit:
            vendor.save()

        return vendor


class BaseOrderForm(forms.Form):
    name = forms.CharField(
        max_length=255,
        required=True,
    )
    phone = forms.CharField(
        max_length=20,
        help_text="format 07xxxxxxxx",
        required=True,
    )
    hostel = forms.CharField(
        max_length=255,
        required=True,
    )
    batch = forms.ModelChoiceField(
        queryset=Batch.objects.none(),
        empty_label="Select Batch",
        required=True,
    )

    def __init__(self, *args, **kwargs):
        runner = kwargs.pop("runner", None)
        print("In init.py of batches")
        super().__init__(*args, **kwargs)
        if runner:
            print("runner found")
            batches = Batch.objects.filter(runner=runner, is_active=True)
            if batches:
                print("batches")
            else:
                print("runner has no batches")
            available_batch_ids = [b.id for b in batches if not b.is_full()]
            if available_batch_ids:
                print("available batches")
            else:
                print("problem here")
            self.fields["batch"].queryset = batches.filter(id__in=available_batch_ids)
            if not self.fields["batch"].queryset.exists():
                print("No available batches")
                self.fields["batch"].help_text = "No batches currently available"


class RestaurantOrderForm(BaseOrderForm):
    quantity = forms.IntegerField(min_value=1, initial=1)


class ParcelOrderForm(BaseOrderForm):
    source = forms.ModelChoiceField(
        queryset=ServiceSource.objects.filter(source_type="parcel"),
        empty_label="Select Parcel Location",
        required=True,
    )
    pickup_code = forms.CharField(
        max_length=255,
        required=True,
    )
    proof_image = forms.ImageField(
        help_text="Upload screenshot message from store",
        required=True,
    )


class ShoppingOrderForm(BaseOrderForm):
    source = forms.ModelChoiceField(
        queryset=ServiceSource.objects.filter(source_type="supermarket"),
        empty_label="Select Store",
        required=True,
    )
    shopping_list_image = forms.ImageField(
        required=True, help_text="Upload a clear shopping list image please"
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    estimated_cost = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=True,
    )


class LocalOrderForm(BaseOrderForm):
    item_name = forms.CharField(
        max_length=255,
        required=True,
    )
    quantity = forms.IntegerField(
        min_value=1,
        initial=1,
    )
    location = forms.CharField(
        max_length=255,
        required=True,
    )
    price = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=True,
    )


class RestaurantForm(forms.ModelForm):
    class Meta:
        model = Restaurant
        fields = ["name", "logo"]


class ServiceSourceForm(forms.ModelForm):
    class Meta:
        model = ServiceSource
        fields = ["name", "source_type", "delivery_fee"]


class FoodOrderForm(forms.Form):
    name = forms.CharField(
        max_length=255,
        required=True,
    )
    phone = forms.CharField(
        max_length=20,
        required=True,
    )
    hostel = forms.CharField(
        max_length=255,
        required=True,
    )
    quantity = forms.IntegerField(
        min_value=1,
        initial=1,
        required=True,
    )


class VendorLoginForm(AuthenticationForm):
    username = forms.CharField(max_length=255)
    password = forms.CharField(max_length=255)


class FoodItemForm(forms.ModelForm):
    class Meta:
        model = FoodItem
        fields = ["name", "image", "base_price", "is_active"]


class RestaurantForm(forms.ModelForm):
    class Meta:
        model = Restaurant
        fields = ["name", "logo", "delivery_fee"]


class RunnerMenuItemForm(forms.ModelForm):
    restaurant = forms.ModelChoiceField(
        queryset=Restaurant.objects.all(),
        empty_label="Select Restaurant",
        required=True,
    )

    class Meta:
        model = RunnerMenuItem
        fields = [
            "name",
            "image",
            "description",
            "category",
            "restaurant",
            "price",
            "is_available",
        ]


class ServiceSourceForm(forms.ModelForm):
    class Meta:
        model = ServiceSource
        fields = ["name", "source_type", "delivery_fee"]


class BatchForm(forms.ModelForm):
    class Meta:
        model = Batch
        fields = ["name", "max_orders", "is_active"]
