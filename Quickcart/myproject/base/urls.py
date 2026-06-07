from django.urls import path, include
from .views import *
from . import views
from django.conf.urls.static import static

urlpatterns = [
    path("", views.home, name="home"),
    path("terms", views.terms, name="terms"),
    path("privacy", views.privacy, name="privacy"),
    path("about", views.about, name="about"),
    path("login/", views.vendor_login, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("post_page/<int:pk>/", views.post_page, name="post_page"),
    path("dashboard_food/<int:pk>/", views.vendor_dashboard1, name="dashboard_food"),
    path(
        "dashboard_runner/<int:pk>/", views.vendor_dashboard2, name="dashboard_runner"
    ),
    # vendor 1 urls
    path(
        "toggle_menu_availability/<int:pk>/",
        views.toggle_menu_availability,
        name="menu_availability",
    ),
    path(
        "toggle_food_availability/<int:pk>/",
        views.toggle_food_availability,
        name="food_availability",
    ),
    path("vendor1_menu/<int:pk>", views.vendor1_menu, name="menu"),
    path("add_food/<int:day>/", views.add_food, name="add_food"),
    path("remove_food/<int:pk>/", views.remove_food, name="remove_food"),
    path(
        "vendor_builder/<int:pk>/",
        views.vendor_menu_builder,
        name="vendor_menu_builder",
    ),
    path("save_food/<int:day>/", views.save_food, name="save_food"),
    path("order_food/<int:pk>/", views.create_food_order, name="order_food"),
    path("food_payment/<int:pk>/", views.food_payment_page, name="vendor1_payment"),
    path("food_orders/<int:pk>/", views.food_orders, name="vendor1_orders"),
    # vendor 2 urls
    path("runner_status/<int:pk>/", views.toggle_runner_status, name="runner_status"),
    path(
        "update_runner_availability/<int:pk>/",
        views.update_runner_availability,
        name="runner_availability",
    ),
    path("orders_page/<int:pk>/", views.orders_page, name="vendor2_orders"),
    path(
        "remove_restaurant/<int:pk>/", views.remove_restaurant, name="remove_restaurant"
    ),
    path("remove_menu_item/<int:pk>/", views.remove_menu_item, name="remove_menu_item"),
    path("remove_source/<int:pk>/", views.remove_source, name="remove_source"),
    path("remove_batch/<int:pk>/", views.remove_batch, name="remove_batch"),
    path("create_restaurant", views.create_restaurant, name="create_restaurant"),
    path("get_restaurant/<int:pk>/", views.get_restaurant, name="get_restaurant"),
    path("edit_restaurant/<int:pk>/", views.edit_restaurant, name="edit_restaurant"),
    path("post_food2/", views.post_food2, name="post_food2"),
    path("get_menu/<int:pk>/", views.get_menu, name="get_menu"),
    path("edit_menu/<int:pk>/", views.edit_menu, name="edit_menu"),
    path("restaurant_menu/<int:pk>/", views.restaurant_menu, name="restaurant_menu"),
    path("restaurant_display/", views.restaurant_display, name="display_restaurants"),
    path("create_source/", views.create_source, name="create_source"),
    path("create_batches/", views.create_batches, name="create_batches"),
    path("toggle_batch/<int:pk>/", views.toggle_batch, name="toggle_batch"),
    path("clear_batch/<int:pk>/", views.clear_batch, name="clear_batch"),
    path("payment_page/<int:pk>/", views.payment_page, name="vendor2_payment"),
    path(
        "create_restaurant_order/<int:pk>/",
        views.create_restaurant_order,
        name="restaurant_order",
    ),
    path("create_parcel_order/", views.create_parcel_order, name="parcel_order"),
    path(
        "create_shopping_order/",
        views.create_shopping_order,
        name="shopping_order",
    ),
    path("create_local_order/", views.create_local_order, name="local_order"),
    # HTMX STUFF
    path("batch_orders/<int:pk>/", views.batch_orders, name="batch_orders"),
    path("toggle_picked/<int:pk>/", views.toggle_picked, name="toggle_picked"),
    path("toggle_delivered/<int:pk>/", views.toggle_delivered, name="toggle_delivered"),
    path("dashboard_stats/<int:pk>/", views.dashboard_stats, name="dashboard_stats"),
    path(
        "batch_settlement/<int:pk>",
        views.mark_batch_ready,
        name="batch_settlement",
    ),
    path(
        "initiate_payment/<int:pk>/<str:order_type>/",
        views.initiate_payment,
        name="initiate_payment",
    ),
    path(
        "initiate_vendor_payment/<int:pk>/",
        views.initiate_vendor_payment,
        name="initiate_vendor_payment",
    ),
    path("api/mpesa/callback/", views.payhero_callback, name="mpesa_callback"),
    path(
        "payment_status/<int:pk>/<str:order_type>/",
        views.payment_status,
        name="payment_status",
    ),
    path(
        "vendor_payment_status/<int:pk>/<str:reference_str>/",
        views.vendor_payment_status,
        name="vendor_payment_status",
    ),
    path("refund_food/<int:pk>/", views.mark_refund_food, name="refund_food"),
    path("refund_runner/<int:pk>/", views.mark_refund_runner, name="refund_runner"),
    path("accounting_page/<int:pk>/", views.accounting_page, name="accounting_page"),
    path("account_today/<int:pk>/", views.account_today, name="account_today"),
    path("upload_receipt/<int:pk>/", views.upload_receipt, name="upload_receipt"),
    path("view_image/<int:pk>/<str:image_type>/", views.view_image, name="view_image"),
    path("delete_receipt/<int:pk>/", views.delete_receipt, name="delete_receipt"),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
