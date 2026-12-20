from django.conf import settings
from rest_framework import serializers

from apps.organization.restaurant.models import (
    KitchenOrder,
    KitchenOrderItem,
    MenuCategory,
    MenuItem,
    RestaurantTable,
    TableServiceRequest,
    TableSession,
)


class MenuCategorySerializer(serializers.ModelSerializer):
    item_count = serializers.SerializerMethodField()

    class Meta:
        model = MenuCategory
        fields = [
            "id",
            "name",
            "description",
            "display_order",
            "is_active",
            "item_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "item_count", "created_at", "updated_at"]

    def get_item_count(self, obj):
        return obj.items.count()


class MenuItemSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True, default=None)

    class Meta:
        model = MenuItem
        fields = [
            "id",
            "category",
            "category_name",
            "product",
            "item_code",
            "name",
            "description",
            "price",
            "is_vatable",
            "vat_rate",
            "is_veg",
            "is_available",
            "prep_time_mins",
            "image_url",
            "enroll_count",
            "display_order",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "product", "category_name", "enroll_count", "created_at", "updated_at"]

    def validate_item_code(self, value):
        if not value:
            return ""
        code = str(value).strip().upper()
        if len(code) > 32:
            raise serializers.ValidationError("Menu code must be 32 characters or fewer.")
        return code

    def validate_price(self, value):
        if value is None or float(value) < 0:
            raise serializers.ValidationError("Price must be 0 or greater.")
        return round(float(value), 2)

    def validate_vat_rate(self, value):
        if value is not None and (float(value) < 0 or float(value) > 100):
            raise serializers.ValidationError("VAT rate must be between 0 and 100.")
        return float(value) if value is not None else 13.0

    def validate_prep_time_mins(self, value):
        if value is None or value == "":
            return 0
        try:
            mins = int(value)
        except (TypeError, ValueError):
            raise serializers.ValidationError("Ready time must be a whole number of minutes.")
        if mins < 0 or mins > 1440:
            raise serializers.ValidationError("Ready time must be between 0 and 1440 minutes.")
        return mins

    def validate_image_url(self, value):
        if not value:
            return ""
        val = str(value).strip()
        if val.startswith(("http://", "https://")):
            if len(val) > 2000:
                raise serializers.ValidationError("Image URL is too long.")
            return val
        allowed_prefixes = (
            "data:image/jpeg;base64,",
            "data:image/jpg;base64,",
            "data:image/png;base64,",
            "data:image/webp;base64,",
        )
        if val.startswith(allowed_prefixes):
            if len(val) > 400_000:
                raise serializers.ValidationError(
                    "Dish photo is too large. Please upload an image under 250 KB."
                )
            return val
        raise serializers.ValidationError(
            "Invalid image format. Upload a JPG, PNG, or WebP photo or provide an http(s) URL."
        )


class KitchenOrderItemSerializer(serializers.ModelSerializer):
    item_code = serializers.CharField(source="menu_item.item_code", read_only=True, default="")

    class Meta:
        model = KitchenOrderItem
        fields = [
            "id",
            "menu_item",
            "item_code",
            "item_name",
            "quantity",
            "unit_price",
            "row_total",
            "is_vatable",
            "vat_rate",
            "vat_amount",
            "notes",
        ]
        read_only_fields = ["id", "row_total", "vat_amount"]


class KitchenOrderSerializer(serializers.ModelSerializer):
    table_name = serializers.CharField(source="table.name", read_only=True)
    table_area = serializers.CharField(source="table.area", read_only=True)
    session_code = serializers.CharField(source="session.session_code", read_only=True)
    items = KitchenOrderItemSerializer(many=True, read_only=True)
    order_total = serializers.SerializerMethodField()

    class Meta:
        model = KitchenOrder
        fields = [
            "id",
            "session",
            "session_code",
            "table",
            "table_name",
            "table_area",
            "kot_number",
            "status",
            "source",
            "notes",
            "items",
            "order_total",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "kot_number",
            "table_name",
            "table_area",
            "session_code",
            "items",
            "order_total",
            "created_at",
            "updated_at",
        ]

    def get_order_total(self, obj):
        return round(
            sum(float(i.row_total or 0.0) + float(i.vat_amount or 0.0) for i in obj.items.all()),
            2,
        )


class TableSessionSerializer(serializers.ModelSerializer):
    table_name = serializers.CharField(source="table.name", read_only=True)
    orders = KitchenOrderSerializer(many=True, read_only=True)
    totals = serializers.SerializerMethodField()
    invoice_bill_number = serializers.SerializerMethodField()

    class Meta:
        model = TableSession
        fields = [
            "id",
            "table",
            "table_name",
            "session_code",
            "status",
            "customer_name",
            "customer_phone",
            "notes",
            "invoice",
            "invoice_bill_number",
            "totals",
            "orders",
            "opened_at",
            "closed_at",
        ]
        read_only_fields = [
            "id",
            "session_code",
            "invoice",
            "invoice_bill_number",
            "totals",
            "orders",
            "opened_at",
            "closed_at",
        ]

    def get_totals(self, obj):
        return obj.compute_totals()

    def get_invoice_bill_number(self, obj):
        return obj.invoice.bill_number if obj.invoice else None


class RestaurantTableSerializer(serializers.ModelSerializer):
    qr_url = serializers.SerializerMethodField()
    active_session = serializers.SerializerMethodField()

    class Meta:
        model = RestaurantTable
        fields = [
            "id",
            "name",
            "area",
            "capacity",
            "qr_token",
            "qr_url",
            "status",
            "is_active",
            "active_session",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "qr_token", "qr_url", "active_session", "created_at", "updated_at"]

    def get_qr_url(self, obj):
        frontend_url = getattr(settings, "FRONTEND_URL", "http://localhost:9000").rstrip("/")
        return f"{frontend_url}/menu/{obj.qr_token}"

    def get_active_session(self, obj):
        session = (
            obj.sessions.filter(status__in=["OPEN", "BILL_REQUESTED"])
            .order_by("-opened_at")
            .first()
        )
        if not session:
            return None
        totals = session.compute_totals()
        pending_kots = session.orders.filter(status__in=["PENDING", "CONFIRMED", "PREPARING"]).count()
        ready_kots = session.orders.filter(status="READY").count()
        return {
            "id": session.id,
            "session_code": session.session_code,
            "status": session.status,
            "customer_name": session.customer_name,
            "customer_phone": session.customer_phone,
            "opened_at": session.opened_at,
            "pending_kots": pending_kots,
            "ready_kots": ready_kots,
            **totals,
        }


class TableServiceRequestSerializer(serializers.ModelSerializer):
    table_id = serializers.IntegerField(source="table.id", read_only=True)
    table_name = serializers.CharField(source="table.name", read_only=True)
    table_area = serializers.CharField(source="table.area", read_only=True)
    qr_token = serializers.CharField(source="table.qr_token", read_only=True)

    class Meta:
        model = TableServiceRequest
        fields = [
            "id",
            "table_id",
            "table_name",
            "table_area",
            "qr_token",
            "request_type",
            "label",
            "message",
            "status",
            "staff_reply",
            "eta_mins",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "table_id",
            "table_name",
            "table_area",
            "qr_token",
            "created_at",
            "updated_at",
        ]
