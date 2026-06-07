from django.contrib.auth import authenticate, login
from django.shortcuts import render, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.shortcuts import render, redirect
from django.db.models import Sum, Count
from django.http import HttpResponseForbidden, HttpResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django_ratelimit.decorators import ratelimit
from django.views.decorators.cache import cache_page
from django.views.decorators.vary import vary_on_headers
from django.contrib import messages
from django.db import transaction
from .models import *
from .forms import *
from django.contrib.auth import logout
import json
import hmac
import hashlib
import base64
import requests
from django.http import JsonResponse
import datetime
from datetime import timedelta
from django.conf import settings
from decimal import Decimal, ROUND_HALF_UP
from django.core.cache import cache


def ratelimited(request, exception):
    return HttpResponse("Too many requests.Please wait a bit.", status=429)


# Create your views here.
def terms(request):
    if request.headers.get("HX-Request"):
        return render(request, "base/terms.html")

    return render(
        request,
        "base/main.html",
        {"content_template": "base/terms.html"},
    )


def privacy(request):
    if request.headers.get("HX-Request"):
        return render(request, "base/privacy.html")

    return render(
        request,
        "base/main.html",
        {"content_template": "base/privacy.html"},
    )


def about(request):
    if request.headers.get("HX-Request"):
        return render(request, "base/about.html")

    return render(
        request,
        "base/main.html",
        {"content_template": "base/about.html"},
    )


def get_auth_header():
    return {
        "Authorization": settings.PAYHERO_AUTH_TOKEN,
        "Content-Type": "application/json",
    }


def vendor_active_required(view_func):
    def wrapper(request, *args, **kwargs):
        if not hasattr(request.user, "vendor"):
            return HttpResponseForbidden()

        if not request.user.vendor.is_active:
            context = {"vendor": request.user.vendor}
            return render(
                request,
                "base/main.html",
                {"content_template": "base/suspended.html", **context},
            )
        return view_func(request, *args, **kwargs)

    return wrapper


def trigger_stk_push_vendor(vendor, reference_str):
    payload = {
        "amount": int(vendor.vendor_debt),
        "phone_number": vendor.phone,
        "channel_id": int(settings.PAYHERO_CHANNEL_ID),
        "provider": "m-pesa",
        "external_reference": reference_str,
        "customer_name": vendor.user.username,
        "callback_url": settings.PAYHERO_CALLBACK_URL,
    }
    response = requests.post(
        settings.PAYHERO_URL,
        json=payload,
        headers=get_auth_header(),
        timeout=15,
    )
    return response.json()


@ratelimit(key="ip", rate="50/h", block=True)
def initiate_vendor_payment(request, pk):
    vendor = get_object_or_404(Vendor, id=pk)

    if request.user != vendor.user:
        return JsonResponse({"error": "Unauthorized"}, status=403)

    if vendor.vendor_debt <= 0:
        return JsonResponse({"error": "No oustanding debt"})

    recent_payment = VendorPayment.objects.filter(
        vendor=vendor,
        created_at__gte=timezone.now() - timedelta(minutes=3),
        status="pending",
    ).exists()

    if recent_payment:
        return JsonResponse(
            {"error": "Please wait before requesting another payment."}, status=429
        )

    reference_str = f"VENDOR-{vendor.id}-{timezone.now().strftime('%Y%m%d%H%M%S')}"

    response = trigger_stk_push_vendor(vendor, reference_str)

    if response.get("success"):
        VendorPayment.objects.create(
            vendor=vendor,
            amount=vendor.vendor_debt,
            payhero_reference=reference_str,
            status="pending",
        )
        if request.headers.get("HX-Request"):
            redirect_url = reverse(
                "vendor_payment_status",
                kwargs={"pk": pk, "reference_str": reference_str},
            )
            django_response = HttpResponse(status=204)  # 204 No Content
            django_response["HX-Redirect"] = redirect_url
            return django_response

        return redirect("vendor_payment_status", pk=pk, reference_str=reference_str)

    return JsonResponse({"error": "Failed to trigger M-Pesa prompt"}, status=400)


def trigger_stk_push(order, order_type):
    if order_type == "food":
        channel_id = settings.FOOD_CHANNEL_ID
    else:
        channel_id = settings.RUNNER_CHANNEL_ID

    payload = {
        "amount": int(order.final_cost),
        "phone_number": order.customer.phone,
        "channel_id": int(channel_id),
        "provider": "m-pesa",
        "external_reference": f"{order.customer.name}-{order.id}-{order_type}",
        "customer_name": order.customer.name,
        "callback_url": settings.PAYHERO_CALLBACK_URL,
    }
    response = requests.post(
        settings.PAYHERO_URL,
        json=payload,
        headers=get_auth_header(),
        timeout=15,
    )
    return response.json()


@ratelimit(key="ip", rate="50/h", block=True)
def initiate_payment(request, pk, order_type):
    if order_type == "food":
        order = get_object_or_404(FoodOrder, id=pk)
    else:
        order = get_object_or_404(TaskOrder, id=pk)

    recent_payment = Payment.objects.filter(
        customer=order.customer,
        created_at__gte=timezone.now() - timedelta(minutes=3),
        status="pending",
    ).exists()

    if recent_payment:
        return JsonResponse(
            {"error": "Please wait before requesting another payment."}, status=429
        )
    response = trigger_stk_push(order, order_type)

    if response.get("success"):
        Payment.objects.create(
            customer=order.customer,
            food_order=order if order_type == "food" else None,
            order=order if order_type != "food" else None,
            amount=order.final_cost,
            payhero_reference=f"{order.customer.name}-{order.id}-{order_type}",
        )
        if request.headers.get("HX-Request"):
            redirect_url = reverse(
                "payment_status", kwargs={"pk": pk, "order_type": order_type}
            )
            django_response = HttpResponse(status=204)  # 204 No Content
            django_response["HX-Redirect"] = redirect_url
            return django_response

        return redirect("payment_status", pk=pk, order_type=order_type)

    return JsonResponse({"error": "Failed to trigger M-Pesa prompt."}, status=400)


@csrf_exempt
def payhero_callback(request):
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"status": "error", "message": "Bad JSON"}, status=400)

    response_data = data.get("response", {})
    top_level_status = data.get("status")

    mpesa_receipt = response_data.get("MPESA_Reference")
    user_reference = response_data.get("User_Reference", "")

    if not user_reference:
        return JsonResponse(
            {"status": "error", "message": "Missing User_Reference"}, status=400
        )

    payment = Payment.objects.filter(payhero_reference=user_reference).first()
    if payment:
        handle_customer_payment_callback(payment, top_level_status, mpesa_receipt)
        return JsonResponse({"status": "ok"})

    vendor_payment = VendorPayment.objects.filter(
        payhero_reference=user_reference
    ).first()
    if vendor_payment:
        handle_vendor_payment_callback(vendor_payment, top_level_status, mpesa_receipt)
        return JsonResponse({"status": "ok"})

    return JsonResponse({"status": "error", "message": "Payment not found"}, status=404)


def handle_customer_payment_callback(payment, top_level_status, mpesa_receipt):
    if payment.status == "success":
        return

    if top_level_status is True:
        payment.mpesa_receipt = mpesa_receipt
        payment.status = "success"
        payment.paid_at = timezone.now()
        payment.save()

        order = payment.food_order or payment.order
        order.status = "paid"
        order.save()

        vendor = order.vendor
        vendor.vendor_debt += order.commission
        vendor.save()

        # Full payment record
        Transaction.objects.create(
            vendor=vendor,
            payment=payment,
            amount=payment.amount,
            type="payment",
            description="Customer Paid Total",
        )
        # Commission owed to platform (for manual settlement later)
        Transaction.objects.create(
            vendor=vendor,
            payment=payment,
            amount=order.commission,
            type="commission",
            description="Platform Commission",
        )

        vendor_amount = (
            order.total_amount if isinstance(order, FoodOrder) else order.delivery_fee
        )
        Transaction.objects.create(
            vendor=vendor,
            payment=payment,
            amount=vendor_amount,
            type="vendor_earning",
            description="Vendor Earning",
        )

    else:
        payment.status = "failed"
        payment.save()


def handle_vendor_payment_callback(vendor_payment, top_level_status, mpesa_receipt):
    if vendor_payment.status == "success":
        return  # idempotency guard

    if top_level_status is True:
        with transaction.atomic():
            vendor = Vendor.objects.select_for_update().get(pk=vendor_payment.vendor_id)

            vendor_payment.mpesa_receipt = mpesa_receipt
            vendor_payment.status = "success"
            vendor_payment.paid_at = timezone.now()
            vendor_payment.save()

            # Clear the debt
            vendor.vendor_debt = max(0, vendor.vendor_debt - vendor_payment.amount)
            vendor.save()

            # Audit trail
            Transaction.objects.create(
                vendor=vendor,
                vendor_payment=vendor_payment,  # FK to VendorPayment (see model below)
                amount=vendor_payment.amount,
                type="debt_payment",
                description="Vendor Settled Commission Debt",
            )
    else:
        vendor_payment.status = "failed"
        vendor_payment.save()


@login_required(login_url=login)
def mark_refund_runner(request, pk):
    order = get_object_or_404(TaskOrder, id=pk, vendor=request.user)
    order.needs_refund = not order.needs_refund
    order.save(request, "partials/", {"order": order})
    return render()


@login_required(login_url=login)
def mark_refund_food(request, pk):
    order = get_object_or_404(FoodOrder, id=pk, vendor=request.user)
    order.needs_refund = not order.needs_refund
    order.save()
    return render(request, "partials/", {"order": order})


def mark_batch_ready(request, pk):
    batch = get_object_or_404(Batch, id=pk, runner=request.user.vendor)
    batch.ready_for_payout = True
    batch.save()
    return HttpResponse("Marked Ready")


# FOOD PAYMENT PAGE
def food_payment_page(request, pk):
    order = get_object_or_404(FoodOrder, id=pk)
    context = {"order": order}
    if request.headers.get("HX-Request"):
        return render(request, "base/payment1.html", context)

    return render(
        request,
        "base/main.html",
        {"content_template": "base/payment1.html", **context},
    )


# PAYMENT PAGE
def payment_page(request, pk):
    order = TaskOrder.objects.get(id=pk)
    context = {
        "order": order,
    }
    if request.headers.get("HX-Request"):
        return render(request, "base/payment2.html", context)

    return render(
        request,
        "base/main.html",
        {"content_template": "base/payment2.html", **context},
    )


def payment_status(request, pk, order_type):
    if order_type == "food":
        order = get_object_or_404(FoodOrder, id=pk)
    else:
        order = get_object_or_404(TaskOrder, id=pk)
    context = {"order": order, "order_type": order_type}
    if request.headers.get("HX-Request"):
        return render(request, "base/payment_status.html", context)

    return render(
        request,
        "base/main.html",
        {"content_template": "base/payment_status.html", **context},
    )


def vendor_payment_status(request, pk, reference_str):
    vendor = get_object_or_404(Vendor, id=pk)

    if request.user != vendor.user:
        return HttpResponseForbidden()

    payment = VendorPayment.objects.filter(
        vendor=vendor, payhero_reference=reference_str
    ).first()

    context = {"vendor": vendor, "payment": payment}
    if request.headers.get("HX-Request"):
        return render(request, "base/vendor_payment_status.html", context)

    return render(
        request,
        "base/main.html",
        {"content_template": "base/vendor_payment_status.html", **context},
    )


######################## BOTH VENDORS ##################################
# HOME PAGE
def home(request):
    cache_key = "home_data"
    data = cache.get(cache_key)

    if not data:
        vendor = Vendor.objects.all()
        food = vendor.filter(vendor_type="food").first()
        runner = vendor.filter(vendor_type="runner").first()
        vendorx = vendor.first()
        availability = RunnerAvailability.objects.filter(vendor=runner).first()
        data = {
            "food": food,
            "runner": runner,
            "vendor": vendorx,
            "availability": availability,
        }
        cache.set(cache_key, data, 60)

    if request.headers.get("HX-Request"):
        return render(request, "base/index.html", data)

    return render(
        request,
        "base/main.html",
        {"content_template": "base/index.html", **data},
    )


# SIGN IN VENDORS
@ratelimit(key="post:username", rate="10/m", block=True)
@ratelimit(key="ip", rate="10/m", block=True)
def vendor_login(request):
    form = VendorLoginForm()
    if request.method == "POST":
        form = VendorLoginForm(data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            messages.success(request, "Logged in successfully.")
            if request.headers.get("HX-Request"):
                response = HttpResponse()
                response["HX-Redirect"] = request.path  # Redirect to current page
                return response

            # If it's a standard request, use a normal redirect
            return redirect(request.path)

        else:
            messages.error(request, "Invalid credentials")
            context = {"form": form}
            return render(
                request,
                "base/main.html",
                {"content_template": "base/forms.html", **context},
            )

    context = {
        "form": form,
        "post_url": reverse("login"),
        "button_text": "Login",
    }
    if request.headers.get("HX-Request"):
        return render(request, "base/forms.html", context)

    return render(
        request, "base/main.html", {"content_template": "base/forms.html", **context}
    )


def logout_view(request):
    logout(request)
    messages.success(request, "Logged out successfully!")
    if request.headers.get("HX-Request"):
        response = HttpResponse()
        response["HX-Refresh"] = "true"
        return response
    return redirect("home")


# COMMISSION CALCULATOR
def calculate_commission(base, delivery=0):
    total = base + delivery
    percent_fee = total * Decimal("0.025")
    flat_fee = Decimal("10")
    commission = (percent_fee + flat_fee).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    return commission


def normalize_phone(phone):
    phone = phone.strip().replace(" ", "")
    if phone.startswith("+"):
        phone = phone[1:]
    if phone.startswith("07") or phone.startswith("01"):
        return "254" + phone[1:]
    if phone.startswith("7") and len(phone) == 9:
        return "254" + phone
    if phone.startswith("1") and len(phone) == 9:
        return "254" + phone
    if phone.startswith("254"):
        return phone
    return phone


# VENDOR DASHBOARD
@login_required(login_url="login/")
def vendor_dashboard1(request, pk):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    food = get_object_or_404(Vendor, id=pk, user=request.user)
    today = timezone.now().date()

    orders = FoodOrder.objects.filter(vendor=food, created_at__date=today)
    total_orders = orders.count()
    total_revenue = orders.aggregate(Sum("total_amount"))["total_amount__sum"] or 0
    vendor_debt = food.vendor_debt

    context = {
        "food": food,
        "total_orders": total_orders,
        "total_revenue": total_revenue,
        "vendor_debt": vendor_debt,
    }

    if request.headers.get("HX-Request"):
        return render(request, "base/dashboard_food.html", context)

    return render(
        request,
        "base/main.html",
        {"content_template": "base/dashboard_food.html", **context},
    )


############################### EXECUTIVE KITCHEN FLOW ############################################
DAYS = [
    (0, "Monday"),
    (1, "Tuesday"),
    (2, "Wednesday"),
    (3, "Thursday"),
    (4, "Friday"),
    (5, "Saturday"),
    (6, "Sunday"),
]


# TOGGLE AVAILABILITY
@require_POST
@login_required(login_url="login/")
def toggle_menu_availability(request, day):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    if request.user.vendor.vendor_type != "food":
        return HttpResponseForbidden()

    vendor = request.user.vendor
    template, _ = MenuTemplate.objects.get_or_create(vendor=vendor, name="Weekly Menu")
    items = TemplateItem.objects.filter(template=template, day_of_week=day)
    is_active = items.filter(is_active=True).exists()
    items.update(is_active=not is_active)
    today = timezone.now().date()
    menu, _ = DailyMenu.objects.get_or_create(vendor=vendor, date=today)
    updated_items = TemplateItem.objects.filter(template=template, day_of_week=day)
    for item in updated_items:
        DailyMenuItem.objects.filter(menu=menu, food_item=item.food_item).update(
            is_available=not is_active
        )
    context = {
        "day": day,
        "items": updated_items,
        "name": dict(DAYS)[day],
        "menu": menu,
    }
    return render(request, "partials/day_block.html", context)


@require_POST
@login_required(login_url="login/")
def toggle_food_availability(request, pk):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    if request.user.vendor.vendor_type != "food":
        return HttpResponseForbidden()

    item = get_object_or_404(TemplateItem, id=pk)
    item.is_active = not item.is_active
    item.save()
    vendor = request.user.vendor
    today = timezone.now().date()
    menu, _ = DailyMenu.objects.get_or_create(vendor=vendor, date=today)
    DailyMenuItem.objects.filter(menu=menu, food_item=item.food_item).update(
        is_available=item.is_active
    )
    return render(request, "partials/food_row.html", {"item": item})


@require_POST
@login_required(login_url="login/")
def remove_food(request, pk):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    if request.user.vendor.vendor_type != "food":
        return HttpResponseForbidden()

    item = get_object_or_404(TemplateItem, id=pk)
    vendor = request.user.vendor
    day = item.day_of_week
    template = item.template
    item.delete()
    messages.success(request, "Item deleted successfully")
    items = TemplateItem.objects.filter(template=template, day_of_week=day)
    today = timezone.now().date()
    menu, _ = DailyMenu.objects.get_or_create(vendor=vendor, date=today)
    context = {"items": items, "day": day, "name": dict(DAYS)[day], "menu": menu}
    return render(request, "partials/day_block.html", context)


# POSTING FOOD ITEMS
@login_required(login_url="login")
def add_food(request, day):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    if request.user.vendor.vendor_type != "food":
        return HttpResponseForbidden()

    form = FoodItemForm()
    context = {"form": form, "day": day}
    return render(request, "partials/add_food.html", context)


@login_required(login_url="login")
def vendor_menu_builder(request, pk):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    if request.user.vendor.vendor_type != "food":
        return HttpResponseForbidden()

    vendor = get_object_or_404(Vendor, id=pk, vendor_type="food")
    template, _ = MenuTemplate.objects.get_or_create(vendor=vendor, name="Weekly Menu")
    items = TemplateItem.objects.filter(template=template)
    items_by_day = {d: [] for d, _ in DAYS}

    for item in items:
        items_by_day[item.day_of_week].append(item)
    today = timezone.now().date()
    menu, _ = DailyMenu.objects.get_or_create(vendor=vendor, date=today)
    context = {"days": DAYS, "items_by_day": items_by_day, "menu": menu, "food": vendor}
    if request.headers.get("HX-Request"):
        return render(request, "base/vendor1_postpage.html", context)

    return render(
        request,
        "base/main.html",
        {"content_template": "base/vendor1_postpage.html", **context},
    )


@login_required(login_url="login")
def save_food(request, day):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    if request.user.vendor.vendor_type != "food":
        return HttpResponseForbidden()

    vendor = request.user.vendor
    template, _ = MenuTemplate.objects.get_or_create(vendor=vendor, name="Weekly Menu")
    form = FoodItemForm(request.POST, request.FILES)
    if form.is_valid():
        food = form.save(commit=False)
        food.vendor = vendor
        food.save()

        TemplateItem.objects.create(
            template=template,
            food_item=food,
            day_of_week=day,
            default_price=food.base_price,
        )

    items = TemplateItem.objects.filter(template=template, day_of_week=day)
    today = timezone.now().date()
    menu, _ = DailyMenu.objects.get_or_create(vendor=vendor, date=today)
    DailyMenuItem.objects.create(
        menu=menu, food_item=food, price=food.base_price, is_available=True
    )
    context = {"items": items, "day": day, "name": dict(DAYS)[day], "menu": menu}
    return render(request, "partials/day_block.html", context)


def generate_daily_menu(vendor):
    today = timezone.now().date()
    weekday = today.weekday()
    template, _ = MenuTemplate.objects.get_or_create(vendor=vendor, name="Weekly Menu")
    menu, _ = DailyMenu.objects.get_or_create(vendor=vendor, date=today)
    template_items = TemplateItem.objects.filter(template=template, day_of_week=weekday)
    for t_item in template_items:
        d_item, created = DailyMenuItem.objects.get_or_create(
            menu=menu,
            food_item=t_item.food_item,
            defaults={
                "price": t_item.default_price,
                "is_available": t_item.is_active,
            },
        )
        if not created:
            d_item.price = t_item.default_price
            d_item.is_available = t_item.is_active
            d_item.save()
    return menu


# MENU DISPLAY
def vendor1_menu(request, pk):
    cache_key = f"vendor1_menu_{pk}"
    data = cache.get(cache_key)

    if not data:
        vendor = get_object_or_404(Vendor, vendor_type="food", id=pk)
        menu = generate_daily_menu(vendor)
        items = []
        if menu and menu.is_active:
            items = list(
                menu.items.filter(is_available=True).select_related("food_item")
            )
            data = {"vendor": vendor, "menu": menu, "items": items}
            cache.set(cache_key, data, 60)

    if request.headers.get("HX-Request"):
        return render(request, "base/vendor1.html", data)

    return render(
        request,
        "base/main.html",
        {"content_template": "base/vendor1.html", **data},
    )


# FOOD ORDER VIEW
@ratelimit(key="ip", rate="20/m", block=True)
def create_food_order(request, pk):
    item = get_object_or_404(FoodItem, id=pk, is_active=True)
    vendor = item.vendor
    if not vendor.is_available:
        return render(request, "base/not_available.html")

    menu = DailyMenu.objects.filter(vendor=vendor, date=timezone.now().date()).first()
    if not menu or not menu.is_active:
        return render(request, "base/menu_available.html")

    if request.method == "POST":
        form = FoodOrderForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            phone = normalize_phone(data["phone"])
            customer = Customer.objects.get_or_create(
                phone=phone, defaults={"name": data["name"]}
            )
            quantity = data["quantity"]
            total = item.base_price * quantity
            commission = calculate_commission(total, 0)
            final_cost = commission + total

            order = FoodOrder.objects.create(
                customer=customer,
                vendor=vendor,
                total_amount=total,
                commission=commission,
                final_cost=final_cost,
            )
            FoodOrderItem.objects.create(
                order=order, food_item=item, quantity=quantity, price=item.base_price
            )
            return redirect("food_payment_page", pk=order.id)
    else:
        form = FoodOrderForm()
    context = {
        "item": item,
        "form": form,
        "post_url": reverse("create_food_order"),
        "button_text": "Order",
    }
    if request.headers.get("HX-Request"):
        return render(request, "base/forms.html", context)

    return render(
        request, "base/main.html", {"content_template": "base/forms.html", **context}
    )


# FOOD DISPLAY
@login_required(login_url="login/")
def food_orders(request, pk):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    if request.user.vendor.vendor_type != "food":
        return HttpResponseForbidden()

    vendor = get_object_or_404(Vendor, id=pk, user=request.user)
    orders = (
        FoodOrderItem.objects.filter(order__vendor=vendor)
        .select_related("order", "food_item")
        .order_by("-order__created_at")
    )
    total_amount = (
        orders.aggregate(Sum("order__total_amount"))["order__total_amount__sum"] or 0
    )
    context = {"orders": orders, "total_amount": total_amount, "food": vendor}
    if request.headers.get("HX-Request"):
        return render(request, "base/order_table.html", context)

    return render(
        request,
        "base/main.html",
        {"content_template": "base/order_table.html", **context},
    )


############################ OBITES = VENDOR 2 = RUNNER ######################


@login_required(login_url="login/")
def vendor_dashboard2(request, pk):
    runner = get_object_or_404(Vendor, id=pk, user=request.user)
    today = timezone.now().date()
    orders = TaskOrder.objects.filter(
        vendor=runner, status="paid", created_at__date=today
    )
    vendor_debt = runner.vendor_debt
    total_delivery = orders.aggregate(Sum("delivery_fee"))["delivery_fee__sum"] or 0
    total_orders = orders.count()
    completed_orders = orders.filter(delivered=True).count()
    pending_orders = int(total_orders) - int(completed_orders)
    total_food_money = orders.aggregate(Sum("base_amount"))["base_amount__sum"] or 0
    total_revenue = int(total_food_money) + int(total_delivery)

    context = {
        "runner": runner,
        "vendor_debt": vendor_debt,
        "total_revenue": total_revenue,
        "total_food_money": total_food_money,
        "total_delivery": total_delivery,
        "total_orders": total_orders,
        "completed_orders": completed_orders,
        "pending_orders": pending_orders,
    }
    if request.headers.get("HX-Request"):
        return render(request, "base/dashboard_runner.html", context)

    return render(
        request,
        "base/main.html",
        {"content_template": "base/dashboard_runner.html", **context},
    )


@login_required(login_url="login/")
def dashboard_stats(request, pk):
    vendor = get_object_or_404(Vendor, id=pk, user=request.user)
    today = timezone.now().date()
    orders = TaskOrder.objects.filter(
        vendor=vendor, status="paid", created_at__date=today
    )
    vendor_debt = vendor.vendor_debt
    total_delivery = orders.aggregate(Sum("delivery_fee"))["delivery_fee__sum"] or 0
    total_orders = orders.count()
    completed_orders = orders.filter(delivered=True).count()
    pending_orders = int(total_orders) - int(completed_orders)
    total_food_money = orders.aggregate(Sum("base_amount"))["base_amount__sum"] or 0
    total_revenue = int(total_food_money) + int(total_delivery)
    context = {
        "vendor_debt": vendor_debt,
        "total_orders": total_orders,
        "total_revenue": total_revenue,
        "total_delivery": total_delivery,
        "total_food_money": total_food_money,
        "completed_orders": completed_orders,
        "pending_orders": pending_orders,
        "runner": vendor,
    }
    return render(request, "partials/dashboard_stats.html", context)


# AVAILABILITY VIEW
@login_required(login_url="login/")
@vendor_active_required
def post_page(request, pk):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    if request.user.vendor.vendor_type != "runner":
        return HttpResponseForbidden()
    runner = get_object_or_404(Vendor, id=pk, user=request.user)
    batches = Batch.objects.filter(runner=runner)
    sources = ServiceSource.objects.filter(vendor=runner)
    availability, _ = RunnerAvailability.objects.get_or_create(vendor=runner)

    context = {
        "runner": runner,
        "batches": batches,
        "sources": sources,
        "availability": availability,
    }

    if request.headers.get("HX-Request"):
        return render(request, "base/post.html", context)

    return render(
        request,
        "base/main.html",
        {"content_template": "base/post.html", **context},
    )


@require_POST
@login_required(login_url="login/")
def toggle_runner_status(request, pk):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    if request.user.vendor.vendor_type != "runner":
        return HttpResponseForbidden()

    runner = get_object_or_404(Vendor, id=pk, user=request.user)

    runner.is_available = not runner.is_available
    runner.save(update_fields=["is_available"])
    return HttpResponse(status=204)


@login_required(login_url="login/")
def update_runner_availability(request, pk):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    if request.user.vendor.vendor_type != "runner":
        return HttpResponseForbidden()

    runner = get_object_or_404(Vendor, id=pk, user=request.user)
    availability, created = RunnerAvailability.objects.get_or_create(vendor=runner)
    if request.method == "POST":

        availability.restaurant_orders = "restaurant_orders" in request.POST
        availability.parcel_orders = "parcel_orders" in request.POST
        availability.shopping_orders = "shopping_orders" in request.POST
        availability.local_orders = "local_orders" in request.POST
        availability.save()

    context = {"availability": availability, "runner": runner}
    return render(request, "partials/runner_availability.html", context)


# ORDERS LIST PAGE
@login_required(login_url="login/")
@vendor_active_required
def orders_page(request, pk):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    if request.user.vendor.vendor_type != "runner":
        return HttpResponseForbidden()

    vendor = get_object_or_404(Vendor, id=pk, user=request.user)
    today = timezone.now().date()
    batches = Batch.objects.filter(runner=vendor)
    batch = batches.first()
    # modified(add status="paid" to the filter)
    orders = TaskOrder.objects.filter(
        vendor=vendor, status="paid", batch__in=batches, created_at__date=today
    )

    context = {
        "runner": vendor,
        "batch": batch,
        "batches": batches,
        "restaurants": orders.filter(task_type="restaurant"),
        "parcels": orders.filter(task_type="parcel"),
        "shoppings": orders.filter(task_type="shopping"),
        "locals": orders.filter(task_type="market"),
    }
    if request.headers.get("HX-Request"):
        return render(request, "base/orders.html", context)

    return render(
        request,
        "base/main.html",
        {"content_template": "base/orders.html", **context},
    )


@login_required(login_url="login/")
def batch_orders(request, pk):
    batch = get_object_or_404(Batch, id=pk, runner=request.user.vendor)
    batch_total = batch.total_orders()
    today = timezone.now().date()
    # (modified add status="paid" to filter please)
    orders = TaskOrder.objects.filter(
        batch=batch, status="paid", created_at__date=today
    ).select_related("customer", "restaurant", "source")
    restaurant_total = (
        orders.filter(task_type="restaurant").aggregate(Sum("base_amount"))[
            "base_amount__sum"
        ]
        or 0
    )

    parcel_total = (
        orders.filter(task_type="parcel").aggregate(Sum("base_amount"))[
            "base_amount__sum"
        ]
        or 0
    )

    shopping_total = (
        orders.filter(task_type="shopping").aggregate(Sum("base_amount"))[
            "base_amount__sum"
        ]
        or 0
    )

    local_total = (
        orders.filter(task_type="market").aggregate(Sum("base_amount"))[
            "base_amount__sum"
        ]
        or 0
    )

    batch_total = orders.aggregate(Sum("base_amount"))["base_amount__sum"] or 0

    context = {
        "batch": batch,
        "batch_total": batch_total,
        "restaurants": orders.filter(task_type="restaurant"),
        "parcels": orders.filter(task_type="parcel"),
        "shoppings": orders.filter(task_type="shopping"),
        "locals": orders.filter(task_type="market"),
        "restaurant_total": restaurant_total,
        "parcel_total": parcel_total,
        "shopping_total": shopping_total,
        "local_total": local_total,
        "batch_total": batch_total,
    }
    return render(request, "partials/batch_orders.html", context)


@require_POST
@login_required(login_url="login/")
def clear_batch(request, pk):
    batch = get_object_or_404(Batch, id=pk, runner=request.user.vendor)
    batch.orders.update(batch=None)
    messages.success(request, "Batch cleared!")
    context = {
        "batch": batch,
        "batch_total": 0,
        "restaurants": [],
        "parcels": [],
        "shoppings": [],
        "locals": [],
        "restaurant_total": 0,
        "parcel_total": 0,
        "shopping_total": 0,
        "local_total": 0,
        "batch_total": 0,
    }
    return render(request, "partials/batch_orders.html", context)


# POSTING RESTAURANTS
@login_required(login_url="login/")
def create_restaurant(request):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    if request.user.vendor.vendor_type != "runner":
        return HttpResponseForbidden()

    form = RestaurantForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        restaurant = form.save(commit=False)
        restaurant.vendor = request.user.vendor
        restaurant.save()
        messages.success(request, "Order places successfully!")
        return redirect("create_restaurant")

    context = {
        "form": form,
        "post_url": reverse("create_restaurant"),
        "button_text": "Create",
    }
    if request.headers.get("HX-Request"):
        return render(request, "base/forms.html", context)

    return render(
        request, "base/main.html", {"content_template": "base/forms.html", **context}
    )


def get_restaurant(request, pk):
    restaurant = get_object_or_404(Restaurant, id=pk, vendor=request.user.vendor)
    return render(request, "partials/restaurant_card.html", {"restaurant": restaurant})


@login_required(login_url="login/")
def edit_restaurant(request, pk):
    restaurant = get_object_or_404(Restaurant, id=pk, vendor=request.user.vendor)
    if request.method == "POST":
        form = RestaurantForm(
            request.POST or None, request.FILES or None, instance=restaurant
        )
        form.save()
        return render(
            request, "partials/restaurant_card.html", {"restaurant": restaurant}
        )
    else:
        form = RestaurantForm(instance=restaurant)
    context = {"restaurant": restaurant, "form": form}
    return render(request, "partials/edit_restaurant.html", context)


@require_POST
@login_required(login_url="login/")
def remove_restaurant(request, pk):
    vendor = request.user.vendor
    restaurant = get_object_or_404(Restaurant, id=pk, vendor=vendor)
    restaurant.delete()
    return HttpResponse("")


@require_POST
@login_required(login_url="login/")
def remove_menu_item(request, pk):
    vendor = request.user.vendor
    menu_item = get_object_or_404(RunnerMenuItem, id=pk, vendor=vendor)
    menu_item.delete()
    return HttpResponse("")


@require_POST
@login_required(login_url="login/")
def remove_source(request, pk):
    vendor = request.user.vendor
    source = get_object_or_404(ServiceSource, id=pk, vendor=vendor)
    source.delete()
    return HttpResponse("")


@require_POST
@login_required(login_url="login/")
def remove_batch(request, pk):
    vendor = request.user.vendor
    batch = get_object_or_404(Batch, id=pk, runner=vendor)
    batch.delete()
    return HttpResponse("")


@login_required(login_url="login/")
def create_batches(request):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    if request.user.vendor.vendor_type != "runner":
        return HttpResponseForbidden()

    form = BatchForm()
    if request.method == "POST":
        form = BatchForm(request.POST)
        if form.is_valid():
            batch = form.save(commit=False)
            batch.runner = request.user.vendor
            form.save()
            messages.success(request, "Batch created successfully!")

            return redirect("create_batches")

    context = {
        "form": form,
        "post_url": reverse("create_batches"),
        "button_text": "Create",
    }
    if request.headers.get("HX-Request"):
        return render(request, "base/forms.html", context)

    return render(
        request, "base/main.html", {"content_template": "base/forms.html", **context}
    )


@login_required(login_url="login/")
@require_POST
def toggle_batch(request, pk):
    batch = get_object_or_404(Batch, id=pk, runner=request.user.vendor)
    batch.is_active = not batch.is_active
    messages.success(request, "Updated!")
    batch.save(update_fields=["is_active"])
    context = {"batch": batch}
    return render(request, "partials/button.html", context)


# POSTING FOOD ITEMS
@login_required(login_url="login/")
def post_food2(request):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    if request.user.vendor.vendor_type != "runner":
        return HttpResponseForbidden()

    form = RunnerMenuItemForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.vendor = request.user.vendor
        item.save()
        messages.success(request, "Food posted!")
        return redirect("post_food2")
    context = {
        "form": form,
        "post_url": reverse("post_food2"),
        "button_text": "Post",
    }
    if request.headers.get("HX-Request"):
        return render(request, "base/forms.html", context)

    return render(
        request, "base/main.html", {"content_template": "base/forms.html", **context}
    )


def get_menu(request, pk):
    item = get_object_or_404(RunnerMenuItem, id=pk, vendor=request.user.vendor)
    return render(request, "partials/menu_card.html", {"item": item})


@login_required(login_url="login/")
def edit_menu(request, pk):
    item = get_object_or_404(RunnerMenuItem, id=pk, vendor=request.user.vendor)
    if request.method == "POST":
        form = RunnerMenuItemForm(
            request.POST or None, request.FILES or None, instance=item
        )
        form.save()
        return render(request, "partials/menu_card.html", {"item": item})
    else:
        form = RunnerMenuItemForm(instance=item)
    context = {"item": item, "form": form}
    return render(request, "partials/edit_menu.html", context)


# RESTAURANT MENU PAGE
def restaurant_menu(request, pk):
    restaurant = Restaurant.objects.get(id=pk)
    cache_key = f"restaurant_menu_{pk}"
    data = cache.get(cache_key)

    if not data:
        items = RunnerMenuItem.objects.filter(restaurant=restaurant, is_available=True)
        data = {
            "foods": list(items.filter(category="food")),
            "addons": list(items.filter(category="add-on")),
            "drinks": list(items.filter(category="drink")),
        }
        cache.set(cache_key, data, 120)

    context = {"restaurant": restaurant, **data}

    if request.headers.get("HX-Request"):
        return render(request, "base/menu.html", context)

    return render(
        request,
        "base/main.html",
        {"content_template": "base/menu.html", **context},
    )


# DISPLAY RESTAURANTS
def restaurant_display(request):
    cache_key = "restaurant_display"
    data = cache.get(cache_key)

    if not data:
        restaurants = list(Restaurant.objects.all())
        data = {"restaurants": restaurants}
        cache.set(cache_key, data, 300)
    else:
        restaurants = data["restaurants"]

    context = {"restaurants": restaurants}
    if request.headers.get("HX-Request"):
        return render(request, "base/restaurant.html", context)

    return render(
        request,
        "base/main.html",
        {"content_template": "base/restaurant.html", **context},
    )


# POSTING SERVICE SOURCE
@login_required(login_url="login/")
def create_source(request):
    if not hasattr(request.user, "vendor"):
        return HttpResponseForbidden()

    if request.user.vendor.vendor_type != "runner":
        return HttpResponseForbidden()

    form = ServiceSourceForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        source = form.save(commit=False)
        source.vendor = request.user.vendor
        source.save()
        messages.success(request, "Source created")
        return redirect("create_source")
    context = {
        "form": form,
        "post_url": reverse("create_source"),
        "button_text": "Create",
    }
    if request.headers.get("HX-Request"):
        return render(request, "base/forms.html", context)

    return render(
        request, "base/main.html", {"content_template": "base/forms.html", **context}
    )


# SHARED ORDER POSTING
def create_runner_order(
    name,
    phone,
    hostel,
    task_type,
    base_amount,
    delivery_fee,
    batch,
    restaurant=None,
    source=None,
    source_name=None,
):
    customer, _ = Customer.objects.get_or_create(phone=phone, defaults={"name": name})
    runner = Vendor.objects.filter(vendor_type="runner").first()
    if not runner or not runner.is_available:
        raise Exception("No active runner")

    availability = RunnerAvailability.objects.filter(vendor=runner).first()

    if task_type == "restaurant" and not availability.restaurant_orders:
        raise Exception("Restaurant orders unavailable")

    if task_type == "parcel" and not availability.parcel_orders:
        raise Exception("Parcel orders unavailable")

    if task_type == "shopping" and not availability.shopping_orders:
        raise Exception("Shopping orders unavailable")

    if task_type == "market" and not availability.local_orders:
        raise Exception("Local orders unavailable")

    if not batch or batch.is_full() or not batch.is_active:
        raise Exception("Batch unavailable")

    commission = calculate_commission(base_amount, delivery_fee)
    total = base_amount + commission + delivery_fee

    order = TaskOrder.objects.create(
        customer=customer,
        vendor=runner,
        task_type=task_type,
        hostel=hostel,
        restaurant=restaurant,
        source=source,
        source_name=source_name,
        batch=batch,
        commission=commission,
        delivery_fee=delivery_fee,
        base_amount=base_amount,
        final_cost=total,
    )

    return order


# RESTAURANT ORDERS
@ratelimit(key="ip", rate="20/m", block=True)
def create_restaurant_order(request, pk):
    item = get_object_or_404(RunnerMenuItem, id=pk)
    restaurant = item.restaurant
    runner = Vendor.objects.filter(vendor_type="runner").first()

    if request.method == "POST":
        form = RestaurantOrderForm(request.POST, runner=runner)

        if form.is_valid():
            data = form.cleaned_data
            quantity = data["quantity"]
            base_total = item.price * quantity

            phone = normalize_phone(data["phone"])

            order = create_runner_order(
                name=data["name"],
                phone=phone,
                hostel=data["hostel"],
                task_type="restaurant",
                base_amount=base_total,
                delivery_fee=restaurant.delivery_fee,
                batch=data["batch"],
                restaurant=restaurant,
            )

            RunnerOrderItem.objects.create(
                order=order,
                name=item.name,
                quantity=quantity,
                price=item.price,
            )

            return redirect("vendor2_payment", pk=order.id)
    else:
        form = RestaurantOrderForm(runner=runner)

    context = {
        "item": item,
        "form": form,
        "post_url": reverse("restaurant_order", kwargs={"pk": item.id}),
        "button_text": "Order",
    }
    if request.headers.get("HX-Request"):
        return render(request, "base/forms.html", context)

    return render(
        request, "base/main.html", {"content_template": "base/forms.html", **context}
    )


# PARCEL ORDERS
@ratelimit(key="ip", rate="20/m", block=True)
def create_parcel_order(request):
    runner = Vendor.objects.filter(vendor_type="runner").first()

    if request.method == "POST":
        form = ParcelOrderForm(request.POST, request.FILES, runner=runner)

        if form.is_valid():
            data = form.cleaned_data
            phone = normalize_phone(data["phone"])
            source = data["source"]

            order = create_runner_order(
                name=data["name"],
                phone=phone,
                hostel=data["hostel"],
                task_type="parcel",
                base_amount=0,
                delivery_fee=source.delivery_fee,
                batch=data["batch"],
                source=source,
            )

            ParcelDetail.objects.create(
                order=order,
                pickup_code=data["pickup_code"],
                proof_image=data["proof_image"],
            )

            return redirect("vendor2_payment", pk=order.id)
    else:
        form = ParcelOrderForm(runner=runner)

    context = {
        "form": form,
        "post_url": reverse("parcel_order"),
        "button_text": "Request",
    }
    if request.headers.get("HX-Request"):
        return render(request, "base/forms.html", context)

    return render(
        request, "base/main.html", {"content_template": "base/forms.html", **context}
    )


# SHOPPING ORDERS
@ratelimit(key="ip", rate="20/m", block=True)
def create_shopping_order(request):
    runner = Vendor.objects.filter(vendor_type="runner").first()

    if request.method == "POST":
        form = ShoppingOrderForm(request.POST, request.FILES, runner=runner)

        if form.is_valid():
            data = form.cleaned_data
            phone = normalize_phone(data["phone"])
            source = data["source"]

            order = create_runner_order(
                name=data["name"],
                phone=phone,
                hostel=data["hostel"],
                task_type="shopping",
                base_amount=data["estimated_cost"],
                delivery_fee=source.delivery_fee,
                batch=data["batch"],
                source=source,
            )

            ShoppingItem.objects.create(
                order=order,
                shopping_list_image=data["shopping_list_image"],
                note=data.get("note"),
            )

            return redirect("vendor2_payment", pk=order.id)
    else:
        form = ShoppingOrderForm(runner=runner)

    context = {
        "form": form,
        "post_url": reverse("shopping_order"),
        "button_text": "Order",
    }
    if request.headers.get("HX-Request"):
        return render(request, "base/forms.html", context)

    return render(
        request, "base/main.html", {"content_template": "base/forms.html", **context}
    )


# KM SHOPPING
@ratelimit(key="ip", rate="20/m", block=True)
def create_local_order(request):
    runner = Vendor.objects.filter(vendor_type="runner").first()

    if request.method == "POST":
        form = LocalOrderForm(request.POST, runner=runner)

        if form.is_valid():
            data = form.cleaned_data
            phone = normalize_phone(data["phone"])

            order = create_runner_order(
                name=data["name"],
                phone=phone,
                hostel=data["hostel"],
                task_type="market",
                base_amount=data["price"],
                delivery_fee=25,
                batch=data["batch"],
            )

            LocalOrderItem.objects.create(
                order=order,
                quantity=data["quantity"],
                hotel=data["location"],
                name=data["item_name"],
            )
            return redirect("vendor2_payment", pk=order.id)
    else:
        form = LocalOrderForm(runner=runner)

    context = {
        "form": form,
        "post_url": reverse("local_order"),
        "button_text": "Order",
    }

    if request.headers.get("HX-Request"):
        return render(request, "base/forms.html", context)

    return render(
        request, "base/main.html", {"content_template": "base/forms.html", **context}
    )


@require_POST
@login_required(login_url="login/")
def toggle_picked(request, pk):
    order = get_object_or_404(TaskOrder, id=pk, vendor=request.user.vendor)
    order.picked = not order.picked
    order.save(update_fields=["picked"])
    return HttpResponse(status=204)


@require_POST
@login_required(login_url="login/")
def toggle_delivered(request, pk):
    order = get_object_or_404(TaskOrder, id=pk, vendor=request.user.vendor)
    order.delivered = not order.delivered
    order.save(update_fields=["delivered"])
    return HttpResponse(status=204)


@vendor_active_required
def accounting_page(request, pk):
    vendor = get_object_or_404(Vendor, id=pk, user=request.user)
    orders = (
        TaskOrder.objects.filter(vendor=vendor, status="paid")
        .select_related("customer", "restaurant", "source")
        .prefetch_related(
            "restaurant_items", "shopping_items", "local_items", "parcel_details"
        )
        .order_by("-created_at")
    )
    context = {"orders": orders, "vendor": vendor}
    if request.headers.get("HX-Request"):
        return render(request, "partials/accounting.html", context)

    return render(
        request,
        "base/main.html",
        {"content_template": "partials/accounting.html", **context},
    )


@login_required(login_url="login/")
@vendor_active_required
def account_today(request, pk):
    vendor = get_object_or_404(Vendor, id=pk, user=request.user)
    today = timezone.now().date()
    # add (status="paid" to te accounting page please)
    orders = (
        TaskOrder.objects.filter(vendor=vendor, status="paid", created_at__date=today)
        .select_related("customer", "restaurant", "source")
        .prefetch_related(
            "restaurant_items", "shopping_items", "local_items", "parcel_details"
        )
        .order_by("-created_at")
    )
    context = {"orders": orders, "vendor": vendor}
    if request.headers.get("HX-Request"):
        return render(request, "base/accounting.html", context)

    return render(
        request,
        "base/main.html",
        {"content_template": "base/accounting.html", **context},
    )


def upload_receipt(request, pk):
    order = get_object_or_404(TaskOrder, id=pk, vendor=request.user.vendor)
    if request.method == "POST" and request.FILES.get("receipt"):
        order.receipt_image = request.FILES["receipt"]
        order.receipt_uploaded_at = timezone.now()
        order.save()
        messages.success(request, "Receipt Uploaded")
    return render(request, "partials/receipt_cell.html", {"order": order})


def view_image(request, pk, image_type):
    order = get_object_or_404(TaskOrder, id=pk, vendor=request.user.vendor)
    image = None
    if image_type == "receipt":
        image = order.receipt_image

    elif image_type == "parcel":
        parcel = order.parcel_details.first()
        if parcel:
            image = parcel.proof_image

    elif image_type == "shopping":
        shopping = order.shopping_items.first()
        if shopping:
            image = shopping.shopping_list_image

    return render(request, "partials/receipt_modal.html", {"image": image})


def delete_receipt(request, pk):
    order = get_object_or_404(TaskOrder, id=pk, vendor=request.user.vendor)
    if order.receipt_image:
        order.receipt_image.delete(save=False)
    order.receipt_image = None
    order.receipt_uploaded_at = None
    order.save()
    context = {"order": order}
    return render(request, "partials/receipt_cell.html", context)
