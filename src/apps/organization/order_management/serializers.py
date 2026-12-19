from rest_framework import serializers

from apps.organization.order_management.models import Order, OrderItem
from apps.organization.sales.models import Client
from apps.organization.sales.serializers import ProductSerializer, ClientSerializer


# ── Order Item serializers ─────────────────────────────────────────────────────


class OrderItemWriteSerializer(serializers.ModelSerializer):
    """Used for creating / updating order line items."""

    class Meta:
        model = OrderItem
        fields = [
            "id",
            "product",
            "quantity",
            "unit_price",
            "discount",
            "row_total",
            "is_vatable",
            "vat_rate",
            "vat_amount",
            "notes",
        ]
        read_only_fields = ["id", "row_total", "vat_amount"]
        extra_kwargs = {
            "is_vatable": {"required": False},
            "vat_rate": {"required": False},
        }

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
            "quantity",
            "unit_price",
            "discount",
            "row_total",
            "is_vatable",
            "vat_rate",
            "vat_amount",
            "notes",
            "created_at",
        ]


# ── Order serializers ──────────────────────────────────────────────────────────


class OrderWriteSerializer(serializers.ModelSerializer):
    """
    Handles Order creation and updates.
    Accepts a nested list of items for bulk create / replace.
    Supports corporate clients (via client FK) and retailer clients.
    """

    items = OrderItemWriteSerializer(many=True, required=True)
    client = serializers.PrimaryKeyRelatedField(
        queryset=Client.objects.all(), required=False, allow_null=True
    )

    class Meta:
        model = Order
        fields = [
            "id",
            "client_type",
            "client",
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
            "delivered_by",
            "remarks",
            "reference_number",
            "items",
        ]
        read_only_fields = [
            "id",
            "order_number",
            "sub_total",
            "total_amount",
        ]

    def validate_items(self, value):
        if not value:
            raise serializers.ValidationError(
                "An order must contain at least one product item."
            )
        return value

    def validate_client_phone(self, value):
        if not value:
            return value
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

    def validate(self, attrs):
        client_type = attrs.get(
            "client_type", getattr(self.instance, "client_type", "corporate")
        )
        client = attrs.get("client", getattr(self.instance, "client", None))
        client_name = attrs.get(
            "client_name", getattr(self.instance, "client_name", None)
        )
        client_phone = attrs.get(
            "client_phone", getattr(self.instance, "client_phone", None)
        )
        request = self.context.get("request")

        if client_type == "corporate":
            if not client:
                raise serializers.ValidationError(
                    {
                        "client": "Client foreign key is required when client_type is 'corporate'."
                    }
                )
            if request:
                from apps.account.models import get_active_organization
                active_org = get_active_organization(request.user, request=request)
                if active_org and client.organization_id == active_org.id:
                    pass
                elif client.user != request.user:
                    raise serializers.ValidationError(
                        {
                            "client": "Selected client does not belong to the active organization or user."
                        }
                    )

            # Populate client details from the linked Client instance if not explicitly provided
            if not client_name:
                attrs["client_name"] = client.client_name
            if not client_phone and client.contact_no:
                attrs["client_phone"] = client.contact_no
            if not attrs.get("client_email") and client.email_address:
                attrs["client_email"] = client.email_address
            if not attrs.get("client_pan") and client.pan_number:
                attrs["client_pan"] = client.pan_number
            if not attrs.get("address_line_1") and client.address_line_1:
                attrs["address_line_1"] = client.address_line_1
            if not attrs.get("province") and client.province:
                attrs["province"] = client.province
            if not attrs.get("postal_code") and client.postal_code:
                attrs["postal_code"] = client.postal_code

        elif client_type == "retailer":
            attrs["client"] = None
            if not client_name:
                raise serializers.ValidationError(
                    {
                        "client_name": "Client name is required when client_type is 'retailer'."
                    }
                )
            if not client_phone:
                raise serializers.ValidationError(
                    {
                        "client_phone": "Client phone is required when client_type is 'retailer'."
                    }
                )

        return attrs

    def _create_items(self, order, items_data):
        for item_data in items_data:
            data = dict(item_data)
            product = data["product"]
            if "is_vatable" not in data:
                data["is_vatable"] = bool(getattr(product, "is_vatable", False))
            if data["is_vatable"]:
                if not data.get("vat_rate"):
                    data["vat_rate"] = float(getattr(product, "vat_rate", 13.0) or 13.0)
            else:
                data["vat_rate"] = 0.0
            OrderItem.objects.create(order=order, **data)

    def _create_sales_invoice(self, order):
        from apps.organization.sales.models import (
            Invoice,
            InvoiceProduct,
            Payment,
            get_nepal_fiscal_year_from_ad,
        )
        from django.utils import timezone

        now = timezone.now()
        fiscal_year = get_nepal_fiscal_year_from_ad(now)
        due_amount = order.due_amount
        invoice_status = (
            "PAID"
            if due_amount <= 0
            else ("PARTIALLY_PAID" if order.amount_paid > 0 else "DUE")
        )
        payment_terms = order.payment_terms or "7 Days"

        retailer_display_name = (
            order.client_name
            if order.client_type == "retailer"
            else (order.client.client_name if order.client else order.client_name)
        )

        invoice = order.invoice
        if invoice:
            invoice.due_amount = due_amount
            invoice.invoice_status = invoice_status
            invoice.payment_terms = payment_terms
            invoice.client_type = order.client_type
            invoice.client = order.client
            invoice.retailer_name = retailer_display_name
            invoice.email_address = order.client_email
            invoice.address_line_1 = order.address_line_1
            invoice.sub_total = order.sub_total
            invoice.taxable_amount = order.taxable_amount
            invoice.non_taxable_amount = order.non_taxable_amount
            invoice.vat_amount = order.vat_amount
            invoice.is_vat_invoice = order.is_vat_order
            invoice.total_amount = order.total_amount
            invoice.shipping_charge = getattr(order, "shipping_charge", 0.0)
            invoice.delivered_by = getattr(order, "delivered_by", "SELF")
            invoice.remarks = order.remarks
            invoice.save()

            # Refresh products
            invoice.products.all().delete()
        else:
            # Get next bill number for this user and fiscal year
            last_invoice = (
                Invoice.objects.filter(user=order.user, fiscal_year=fiscal_year)
                .order_by("-bill_number")
                .first()
            )
            bill_number = (
                (last_invoice.bill_number + 1)
                if (last_invoice and last_invoice.bill_number)
                else 1
            )

            invoice = Invoice.objects.create(
                user=order.user,
                date=now,
                bill_number=bill_number,
                due_amount=due_amount,
                remarks=order.remarks,
                invoice_status=invoice_status,
                payment_terms=payment_terms,
                client_type=order.client_type,
                client=order.client,
                retailer_name=retailer_display_name,
                email_address=order.client_email,
                address_line_1=order.address_line_1,
                sub_total=order.sub_total,
                taxable_amount=order.taxable_amount,
                non_taxable_amount=order.non_taxable_amount,
                vat_amount=order.vat_amount,
                is_vat_invoice=order.is_vat_order,
                total_amount=order.total_amount,
                shipping_charge=getattr(order, "shipping_charge", 0.0),
                delivered_by=getattr(order, "delivered_by", "SELF"),
            )

        if order.invoice_id != invoice.id:
            order.invoice = invoice
            order.save(update_fields=["invoice"])

        for item in order.items.all():
            InvoiceProduct.objects.create(
                user=order.user,
                organization=order.organization,
                product=item.product,
                quantity=item.quantity,
                invoice=invoice,
                rate=item.unit_price,
                row_total=item.row_total,
                is_vatable=item.is_vatable,
                vat_rate=item.vat_rate,
                vat_amount=item.vat_amount,
            )

        amount_paid = getattr(order, "amount_paid", 0.0)
        if amount_paid > 0:
            Payment.objects.update_or_create(
                invoice=invoice,
                defaults={
                    "payment_type": "invoice",
                    "amount_paid": amount_paid,
                    "payment_status": "FULLY_PAID",
                    "payment_method": getattr(order, "payment_method", None) or "CASH",
                    "remarks": f"Payment for Order {order.order_number}",
                },
            )

    def create(self, validated_data):
        from django.db import transaction

        with transaction.atomic():
            items_data = validated_data.pop("items")
            request = self.context.get("request")

            order = Order(**validated_data)
            if request:
                order.user = request.user
                from apps.account.models import get_active_organization
                order.organization = get_active_organization(request.user, request=request)
            order.save()

            self._create_items(order, items_data)

            # Recalculate totals after items are saved
            order.calculate_totals()
            order.save(update_fields=[
                "sub_total",
                "taxable_amount",
                "non_taxable_amount",
                "vat_amount",
                "is_vat_order",
                "total_amount",
            ])

            # Do not create sales invoice automatically when order is created
            # self._create_sales_invoice(order)

            return order

    def update(self, instance, validated_data):
        from django.db import transaction

        with transaction.atomic():
            items_data = validated_data.pop("items", None)

            for attr, value in validated_data.items():
                setattr(instance, attr, value)
            instance.save()

            if items_data is not None:
                # Replace all items
                instance.items.all().delete()
                self._create_items(instance, items_data)

            instance.calculate_totals()
            instance.save(update_fields=[
                "sub_total",
                "taxable_amount",
                "non_taxable_amount",
                "vat_amount",
                "is_vat_order",
                "total_amount",
            ])

            # Only sync sales invoice if an invoice already exists for this order
            if instance.invoice_id:
                self._create_sales_invoice(instance)

            return instance


class OrderReadSerializer(serializers.ModelSerializer):
    """Used for reading / listing orders — includes nested items, client details and computed fields."""

    items = OrderItemReadSerializer(many=True, read_only=True)
    created_by = serializers.SerializerMethodField()
    client_details = ClientSerializer(source="client", read_only=True)

    class Meta:
        model = Order
        fields = [
            "id",
            "order_number",
            "invoice",
            "created_by",
            "client_type",
            "client",
            "client_details",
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
            "taxable_amount",
            "non_taxable_amount",
            "vat_amount",
            "is_vat_order",
            "discount_amount",
            "shipping_charge",
            "delivered_by",
            "total_amount",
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
