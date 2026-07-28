from django.contrib import admin
from apps.order_management.models import Order, OrderItem


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 1
    readonly_fields = ("row_total",)
    fields = ("product", "quantity", "unit_price", "discount", "row_total", "notes")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_number",
        "client_type",
        "client",
        "client_name",
        "client_phone",
        "order_status",
        "payment_status",
        "total_amount",
        "created_at",
    )
    list_filter = ("client_type", "order_status", "payment_status", "priority", "delivery_type")
    search_fields = ("order_number", "client_name", "client_phone", "client_email", "client__client_name")
    readonly_fields = (
        "order_number",
        "unique_id",
        "sub_total",
        "total_amount",
        "due_amount",
        "created_at",
        "updated_at",
    )
    inlines = [OrderItemInline]
    ordering = ("-created_at",)


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ("order", "product", "quantity", "unit_price", "row_total")
    search_fields = ("product__name", "order__order_number")
    readonly_fields = ("row_total", "created_at")
