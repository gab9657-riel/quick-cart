from django.db import models
from django.contrib.auth.models import User
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.dispatch import receiver
from django.db.models.signals import post_save


# Create your models here.
class Vendor(models.Model):
    user = models.OneToOneField(
        User, on_delete=models.CASCADE, null=True, blank=True, related_name="vendor"
    )
    VENDOR_TYPE = [("food", "Food Vendor"), ("runner", "Runner")]
    phone = models.CharField(max_length=20)
    vendor_type = models.CharField(max_length=20, choices=VENDOR_TYPE)
    till_number = models.CharField(max_length=20, blank=True, null=True)
    is_available = models.BooleanField(default=True)
    vendor_debt = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    debt_limit = models.DecimalField(max_digits=8, decimal_places=2, default=5000)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.user.username

    def save(self, *args, **kwargs):
        if self.vendor_debt >= self.debt_limit:
            self.is_active = False

        elif self.vendor_debt == 0 and not self.is_active:
            self.is_active = True

        super().save(*args, **kwargs)


class Customer(models.Model):
    phone = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=255, blank=True)
    email = models.EmailField(blank=True)

    def __str__(self):
        return self.phone


# EXECUTIVE KITCHEN
class FoodItem(models.Model):
    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE)
    name = models.CharField(max_length=255)
    image = models.ImageField(upload_to="food1/")
    base_price = models.DecimalField(max_digits=8, decimal_places=2)
    is_active = models.BooleanField(default=True)

    def clean(self):
        if hasattr(self, "vendor") and self.vendor:
            if self.vendor.vendor_type != "food":
                raise ValidationError("Vendor must be a Food vendor")

    def __str__(self):
        return self.name


class MenuTemplate(models.Model):
    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE)
    name = models.CharField(max_length=255)

    def __str__(self):
        return f"{self.name} ({self.vendor.user.username})"


class TemplateItem(models.Model):
    template = models.ForeignKey(
        MenuTemplate, on_delete=models.CASCADE, related_name="items"
    )
    food_item = models.ForeignKey(FoodItem, on_delete=models.CASCADE)
    day_of_week = models.IntegerField()
    default_price = models.DecimalField(max_digits=8, decimal_places=2)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.food_item.name} - Day {self.day_of_week}"


class DailyMenu(models.Model):
    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE)
    date = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        unique_together = ("vendor", "date")


class DailyMenuItem(models.Model):
    menu = models.ForeignKey(DailyMenu, on_delete=models.CASCADE, related_name="items")
    food_item = models.ForeignKey(FoodItem, on_delete=models.CASCADE)
    price = models.DecimalField(max_digits=8, decimal_places=2)
    is_available = models.BooleanField(default=True)


class Batch(models.Model):
    runner = models.ForeignKey(Vendor, on_delete=models.CASCADE)
    name = models.CharField(max_length=50)
    max_orders = models.PositiveIntegerField(default=50)
    created_at = models.DateTimeField(auto_now_add=True)
    ready_for_payout = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    def clean(self):
        if hasattr(self, "vendor") and self.vendor:
            if self.runner.vendor_type != "runner":
                raise ValidationError("Vendor must be a runner")

    def total_orders(self):
        return self.orders.filter(status="paid").count()

    def is_full(self):
        return self.total_orders() >= self.max_orders

    def __str__(self):
        return f"{self.name}"


class FoodOrder(models.Model):
    STATUS = [
        ("pending", "Pending"),
        ("paid", "Paid"),
        ("assigned", "Assigned"),
        ("completed", "Completed"),
        ("cancelled", "Cancelled"),
    ]
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE)
    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    commission = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    final_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=STATUS, default="pending")
    needs_refund = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        if hasattr(self, "vendor") and self.vendor:
            if self.vendor.vendor_type != "food":
                raise ValidationError("Vendor must be a Food vendor")

    def __str__(self):
        return f"Order #{self.id} - {self.vendor.user.username}"


class FoodOrderItem(models.Model):
    order = models.ForeignKey(FoodOrder, on_delete=models.CASCADE, related_name="items")
    food_item = models.ForeignKey(FoodItem, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=8, decimal_places=2)

    def subtotal(self):
        return self.quantity * self.price


# OBITES
class RunnerAvailability(models.Model):
    vendor = models.OneToOneField(Vendor, on_delete=models.CASCADE)
    restaurant_orders = models.BooleanField(default=True)
    parcel_orders = models.BooleanField(default=True)
    shopping_orders = models.BooleanField(default=True)
    local_orders = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.vendor.user.username} availability"


class Restaurant(models.Model):
    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE, blank=True, null=True)
    name = models.CharField(max_length=255)
    logo = models.ImageField(upload_to="restaurant_logos/")
    delivery_fee = models.DecimalField(max_digits=6, decimal_places=2)

    def __str__(self):
        return self.name


class RunnerMenuItem(models.Model):
    CATEGORIES = [("food", "Food"), ("add-on", "Add on"), ("drink", "Drink")]
    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE)
    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE)
    name = models.CharField(max_length=255)
    description = models.CharField(max_length=255, blank=True, null=True)
    category = models.CharField(max_length=255, choices=CATEGORIES, default="food")
    price = models.DecimalField(max_digits=8, decimal_places=2)
    image = models.ImageField(upload_to="menu_items/")
    is_available = models.BooleanField(default=True)

    def clean(self):
        if hasattr(self, "vendor") and self.vendor:
            if self.restaurant.vendor != self.vendor:
                raise ValidationError("Restaurant does not belong to this vendor")

            if self.vendor.vendor_type != "runner":
                raise ValidationError("Vendor must be a runner")

    def __str__(self):
        return f"{self.name} - {self.restaurant.name}"


class ServiceSource(models.Model):
    SOURCE_TYPE = [
        ("supermarket", "Supermarket"),
        ("parcel", "Parcel"),
    ]
    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE, blank=True, null=True)
    name = models.CharField(max_length=255)
    source_type = models.CharField(max_length=255, choices=SOURCE_TYPE)
    delivery_fee = models.DecimalField(max_digits=6, decimal_places=2)

    def __str__(self):
        return f"{self.name} ({self.source_type})"


class TaskOrder(models.Model):
    TASK_TYPE = [
        ("restaurant", "Restaurant"),
        ("shopping", "Shopping"),
        ("parcel", "Parcel"),
        ("market", "Local Market"),
    ]
    STATUS = [
        ("pending", "Pending"),
        ("paid", "Paid"),
        ("assigned", "Assigned"),
        ("completed", "Completed"),
        ("cancelled", "Cancelled"),
    ]
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE)
    vendor = models.ForeignKey(Vendor, on_delete=models.SET_NULL, blank=True, null=True)
    task_type = models.CharField(max_length=20, choices=TASK_TYPE)
    instructions = models.TextField(blank=True)
    hostel = models.CharField(max_length=255)
    needs_refund = models.BooleanField(default=False)
    receipt_image = models.ImageField(upload_to="receipts/", null=True, blank=True)
    receipt_uploaded_at = models.DateTimeField(null=True, blank=True)

    restaurant = models.ForeignKey(
        Restaurant, on_delete=models.SET_NULL, null=True, blank=True
    )  # for restaurants
    source = models.ForeignKey(
        ServiceSource, on_delete=models.SET_NULL, null=True, blank=True
    )  # for parcels
    source_name = models.CharField(max_length=255, null=True, blank=True)  # for local

    base_amount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    delivery_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    commission = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    final_cost = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )

    batch = models.ForeignKey(
        Batch, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders"
    )
    status = models.CharField(max_length=20, choices=STATUS, default="pending")
    delivered = models.BooleanField(default=False)
    picked = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        if hasattr(self, "vendor") and self.vendor:
            if self.vendor.vendor_type != "runner":
                raise ValidationError("Vendor must be a runner")

    def __str__(self):
        return f"{self.task_type} - {self.customer}"


class ShoppingItem(models.Model):
    order = models.ForeignKey(
        TaskOrder, on_delete=models.CASCADE, related_name="shopping_items"
    )
    shopping_list_image = models.ImageField(
        upload_to="shopping/", blank=True, null=True
    )
    note = models.TextField(blank=True, null=True)


class LocalOrderItem(models.Model):
    order = models.ForeignKey(
        TaskOrder, on_delete=models.CASCADE, related_name="local_items"
    )
    name = models.CharField(max_length=255)
    hotel = models.CharField(max_length=255)
    quantity = models.PositiveIntegerField()


class ParcelDetail(models.Model):
    order = models.ForeignKey(
        TaskOrder, on_delete=models.CASCADE, related_name="parcel_details"
    )
    pickup_code = models.CharField(max_length=255)
    proof_image = models.ImageField(upload_to="parcel_proofs/")


class RunnerOrderItem(models.Model):
    order = models.ForeignKey(
        TaskOrder, on_delete=models.CASCADE, related_name="restaurant_items"
    )
    name = models.CharField(max_length=255)
    quantity = models.PositiveIntegerField()
    price = models.DecimalField(max_digits=8, decimal_places=2)


class BatchOrder(models.Model):
    batch = models.ForeignKey(
        Batch, on_delete=models.CASCADE, related_name="batch_orders"
    )
    order = models.ForeignKey(TaskOrder, on_delete=models.CASCADE)
    assigned_at = models.DateTimeField(auto_now_add=True)


class Payment(models.Model):
    STATUS = [
        ("pending", "Pending"),
        ("success", "Success"),
        ("failed", "Failed"),
    ]
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE)
    order = models.ForeignKey(
        TaskOrder, on_delete=models.CASCADE, null=True, blank=True
    )
    food_order = models.ForeignKey(
        FoodOrder, null=True, blank=True, on_delete=models.CASCADE
    )
    payhero_reference = models.CharField(
        max_length=255, unique=True, blank=True, null=True
    )
    mpesa_receipt = models.CharField(max_length=150, unique=True, blank=True, null=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    paid_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.reference} - {self.status}"


class VendorPayment(models.Model):
    STATUS = [("pending", "Pending"), ("success", "Success"), ("failed", "Failed")]

    vendor = models.ForeignKey(
        Vendor, on_delete=models.CASCADE, related_name="payments"
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payhero_reference = models.CharField(max_length=255, unique=True)
    mpesa_receipt = models.CharField(max_length=255, blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)


class Transaction(models.Model):
    TRANSACTION_TYPE = [
        ("payment", "Customer Payment"),
        ("commission", "Platform Commission"),
        ("vendor_earning", "Vendor Earning"),
        ("debt_payment", "Debt Cleared"),
    ]
    vendor = models.ForeignKey(
        Vendor, on_delete=models.CASCADE, related_name="transactions"
    )
    payment = models.ForeignKey(
        Payment, on_delete=models.CASCADE, null=True, blank=True
    )
    vendor_payment = models.ForeignKey(
        VendorPayment, on_delete=models.CASCADE, null=True, blank=True
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    type = models.CharField(max_length=20, choices=TRANSACTION_TYPE)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.vendor} - {self.type} - {self.amount}"


class Payout(models.Model):
    STATUS = [
        ("pending", "Pending"),
        ("success", "Success"),
        ("failed", "Failed"),
    ]

    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    reference = models.CharField(max_length=150, unique=True)
    paystack_transfer_code = models.CharField(max_length=150, blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.vendor} - {self.amount}"
