from rest_framework import serializers

from apps.order_management.models import Order, OrderItem
from apps.sales.serializers import ProductSerializer


# ── Order Item serializers ─────────────────────────────────────────────────────


class OrderItemWriteSerializer(serializers.ModelSerializer):
    """Used for creating / updating order line items."""

    class Meta:
        model = OrderItem
        fields = [
            "id",
            "product",
            "product_name",
            "quantity",
            "unit_price",
            "discount",
            "row_total",
            "notes",
        ]
        read_only_fields = ["id", "row_total"]

    def validate(self, attrs):
        quantity = attrs.get("quantity", 1)
        unit_price = attrs.get("unit_price", 0)
        discount = attrs.get("discount", 0)

        if unit_price <= 0:
            raise serializers.ValidationError(
                {"unit_price": "Unit price must be greater than 0."}
            )
        if discount < 0:
            raise serializers.ValidationError(
                {"discount": "Discount cannot be negative."}
            )
        if discount >= unit_price:
            raise serializers.ValidationError(
                {"discount": "Discount cannot be equal to or greater than unit price."}
            )
        if quantity <= 0:
            raise serializers.ValidationError(
                {"quantity": "Quantity must be at least 1."}
            )
        return attrs


class OrderItemReadSerializer(serializers.ModelSerializer):
    """Used for reading order items — includes full product details."""

    product = ProductSerializer(read_only=True)

    class Meta:
        model = OrderItem
        fields = [
            "id",
            "product",
            "product_name",
            "quantity",
            "unit_price",
            "discount",
            "row_total",
            "notes",
            "created_at",
        ]


# ── Order serializers ──────────────────────────────────────────────────────────


class OrderWriteSerializer(serializers.ModelSerializer):
    """
    Handles Order creation and updates.
    Accepts a nested list of items for bulk create / replace.
    """

    items = OrderItemWriteSerializer(many=True, required=True)

    class Meta:
        model = Order
        fields = [
            "id",
            "client_name",
            "client_phone",
            "client_email",
            "client_pan",
            "address_line_1",
            "address_line_2",
            "city",
            "district",
            "province",
            "postal_code",
            "order_status",
            "priority",
            "delivery_type",
            "expected_delivery_date",
            "discount_amount",
            "shipping_charge",
            "tax_amount",
            "amount_paid",
            "payment_method",
            "payment_status",
            "remarks",
            "reference_number",
            "items",
        ]
        read_only_fields = [
            "id",
            "order_number",
            "sub_total",
            "total_amount",
            "due_amount",
        ]

    def validate_items(self, value):
        if not value:
            raise serializers.ValidationError(
                "An order must contain at least one product item."
            )
        return value

    def validate_client_phone(self, value):
        # Basic Nepal phone validation (10 digits starting with 97/98 or 6-digit landlines)
        digits = value.replace(" ", "").replace("-", "")
        if not digits.isdigit():
            raise serializers.ValidationError(
                "Phone number must contain digits only."
            )
        if len(digits) not in (7, 10):
            raise serializers.ValidationError(
                "Phone number must be 7 (landline) or 10 (mobile) digits."
            )
        return value

    def _create_items(self, order, items_data):
        for item_data in items_data:
            # Snapshot product name if not provided
            if not item_data.get("product_name"):
                item_data["product_name"] = item_data["product"].name
            OrderItem.objects.create(order=order, **item_data)

    def create(self, validated_data):
        items_data = validated_data.pop("items")
        request = self.context.get("request")

        order = Order(**validated_data)
        if request:
            order.user = request.user
        order.save()

        self._create_items(order, items_data)

        # Recalculate totals after items are saved
        order.calculate_totals()
        order.save(update_fields=["sub_total", "total_amount", "due_amount"])
        return order

    def update(self, instance, validated_data):
        items_data = validated_data.pop("items", None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if items_data is not None:
            # Replace all items
            instance.items.all().delete()
            self._create_items(instance, items_data)

        instance.calculate_totals()
        instance.save(update_fields=["sub_total", "total_amount", "due_amount"])
        return instance


class OrderReadSerializer(serializers.ModelSerializer):
    """Used for reading / listing orders — includes nested items and computed fields."""

    items = OrderItemReadSerializer(many=True, read_only=True)
    created_by = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            "id",
            "order_number",
            "created_by",
            "client_name",
            "client_phone",
            "client_email",
            "client_pan",
            "address_line_1",
            "address_line_2",
            "city",
            "district",
            "province",
            "postal_code",
            "order_status",
            "priority",
            "delivery_type",
            "expected_delivery_date",
            "sub_total",
            "discount_amount",
            "shipping_charge",
            "tax_amount",
            "total_amount",
            "amount_paid",
            "due_amount",
            "payment_method",
            "payment_status",
            "remarks",
            "reference_number",
            "items",
            "created_at",
            "updated_at",
        ]

    def get_created_by(self, obj):
        if obj.user:
            return {
                "id": obj.user.id,
                "username": getattr(obj.user, "username", ""),
                "email": getattr(obj.user, "email", ""),
            }
        return None


class OrderStatusUpdateSerializer(serializers.ModelSerializer):
    """Lightweight serializer for updating just the order status."""

    class Meta:
        model = Order
        fields = ["order_status", "remarks"]
