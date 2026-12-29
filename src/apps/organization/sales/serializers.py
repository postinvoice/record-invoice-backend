from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from rest_framework import serializers


class RoundingDecimalField(serializers.DecimalField):
    """DecimalField that accepts arbitrary floats/strings and rounds to decimal_places."""

    def to_internal_value(self, data):
        if data is not None and not isinstance(data, bool):
            try:
                dec = Decimal(str(data).strip())
                if dec.is_finite() and self.decimal_places is not None:
                    quant = Decimal("1").scaleb(-self.decimal_places)
                    data = str(dec.quantize(quant, rounding=ROUND_HALF_UP))
            except (InvalidOperation, ValueError, TypeError):
                pass
        return super().to_internal_value(data)

from .models import (
    Product,
    ProductQR,
    Client,
    InvoiceProduct,
    Invoice,
    Payment,
    CreditNote,
    YtoClaim,
    Support,
    CreditNoteProduct,
)

from django.db.models import Sum


class ProductQRSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductQR
        fields = [
            "id",
            "product",
            "qr_token",
            "version",
            "is_active",
            "product_name",
            "brand",
            "mrp",
            "rate",
            "size",
            "color",
            "net_weight",
            "ingredients",
            "description",
            "where_to_buy",
            "extra_attributes",
            "batch_note",
            "company_name",
            "company_address",
            "company_phone",
            "company_email",
            "company_pan",
            "company_registration_number",
            "created_at",
        ]
        read_only_fields = fields


class ProductSerializer(serializers.ModelSerializer):
    active_qr_token = serializers.SerializerMethodField()
    qr_count = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = "__all__"

    def get_active_qr_token(self, obj):
        qr = obj.qr_codes.filter(is_active=True).order_by("-version").first()
        return qr.qr_token if qr else None

    def get_qr_count(self, obj):
        return obj.qr_codes.count()

    def validate_mrp(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError("MRP cannot be negative.")
        return value

    def validate_extra_attributes(self, value):
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError("extra_attributes must be an object.")
        if len(value) > 30:
            raise serializers.ValidationError("Maximum 30 custom attributes allowed.")
        cleaned = {}
        for k, v in value.items():
            key = str(k).strip()[:64]
            if not key or v is None:
                continue
            val_str = str(v).strip()[:300]
            if val_str:
                cleaned[key] = val_str
        return cleaned

    def validate_vat_rate(self, value):
        if value is not None and (value < 0 or value > 100):
            raise serializers.ValidationError("VAT rate must be between 0 and 100.")
        return value


class ClientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Client
        fields = "__all__"
        read_only_fields = ("user", "created_at", "updated_at", "slug", "unique_id")
        extra_kwargs = {
            "client_name": {"required": True},
            "address_line_1": {"required": True},
            "contact_number": {"required": True},
            "pan_number": {"required": True},
        }

    def validate(self, attrs):
        """Add custom validation if needed"""
        print("Validating data:", attrs)
        return attrs

    # def create(self, validated_data):
    #     # Remove user from validated_data as it will be set in the view
    #     # validated_data.pop("user", None)
    #     request = self.context.get("request")
    #     validated_data["user"] = request.user
    #     print("Creating client instance with validated_data:", validated_data)
    #     return Client(**validated_data)


class InvoiceProductGetSerializer(serializers.ModelSerializer):
    rate = serializers.FloatField()
    quantity = serializers.IntegerField()
    product = ProductSerializer()

    class Meta:
        model = InvoiceProduct
        fields = "__all__"


class InvoiceProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceProduct
        fields = "__all__"

    def validate(self, attrs):
        quantity = attrs.get("quantity")
        rate = attrs.get("rate")
        row_total = attrs.get("row_total")

        expected = round(float(quantity) * float(rate), 2)
        if abs(expected - float(row_total)) > 0.01:
            raise serializers.ValidationError(
                {
                    "row_total": f"Row total must equal quantity × rate {row_total}-({expected})."
                }
            )
        return attrs

    # def create(self, validated_data):
    #     invoice = self.context['invoice']
    #     return InvoiceProduct.objects.create(invoice=invoice, **validated_data)


class InvoiceSerializer(serializers.ModelSerializer):
    bill_number = serializers.IntegerField()
    total_amount = serializers.FloatField()

    def validate_products(self, value):
        if not value:
            raise serializers.ValidatingError("No products found")

    class Meta:
        model = Invoice
        fields = "__all__"


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = "__all__"

    # def create(self, validated_data):
    #     invoice_products_data = validated_data.pop('invoice_products')
    #     invoice = Invoice.objects.create(**validated_data)
    #     for invoice_product_data in invoice_products_data:
    #         serializer = InvoiceProductSearilizer(data=invoice_product_data, context={'invoice': invoice})
    #         serializer.is_valid(raise_exception=True)
    #         serializer.save()
    #     return invoice


# class SettingsSearilizers(serializers.ModelSerializer):
#     class Meta:
#         model = Setting
#         fields = "__all__"


class CreditNoteProductSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = CreditNoteProduct
        fields = "__all__"

    def validate(self, attrs):
        quantity = attrs.get("quantity")
        price = attrs.get("price")
        row_total = attrs.get("row_total")

        calculated_total = float(quantity) * float(price)
        if row_total is None:
            attrs["row_total"] = calculated_total
        else:
            if abs(calculated_total - float(row_total)) > 0.01:
                raise serializers.ValidationError(
                    {"row_total": f"Row total must equal quantity × price ({calculated_total})."}
                )
        return attrs


class CreditNoteSerializer(serializers.ModelSerializer):
    bill_number = serializers.SerializerMethodField()
    bs_date = serializers.SerializerMethodField()
    client_name = serializers.SerializerMethodField()
    credit_note_products = CreditNoteProductSerializer(many=True, read_only=True)
    total_amount = RoundingDecimalField(max_digits=12, decimal_places=2)

    class Meta:
        model = CreditNote
        fields = "__all__"

    def get_bill_number(self, obj):
        return obj.invoice.bill_number if obj.invoice else None

    def get_bs_date(self, obj):
        if obj.invoice and obj.invoice.bs_date:
            return obj.invoice.bs_date
        if obj.date_issued:
            try:
                import nepali_datetime
                return str(nepali_datetime.date.from_datetime_date(obj.date_issued))
            except Exception:
                pass
        return None

    def get_client_name(self, obj):
        if obj.invoice:
            return obj.invoice.client.client_name
        return obj.client.client_name if obj.client else None

    def validate(self, attrs):
        invoice = attrs.get("invoice", self.instance.invoice if self.instance else None)
        client = attrs.get("client", self.instance.client if self.instance else None)
        request = self.context.get("request")
        user = request.user if request else None

        from apps.account.models import get_active_organization
        active_org = get_active_organization(user, request=request) if user and request else None

        if not invoice and not client:
            raise serializers.ValidationError(
                "Either 'invoice' or 'client' must be provided."
            )

        if invoice:
            # Check owner of invoice
            if active_org and invoice.organization == active_org:
                pass
            elif user and invoice.user != user:
                raise serializers.ValidationError(
                    "You do not have permission to access the selected invoice."
                )
            # If client is not provided, populate it from invoice
            if not client:
                attrs["client"] = invoice.client
            else:
                # If both are provided, ensure they match
                if invoice.client != client:
                    raise serializers.ValidationError(
                        "The selected client does not match the invoice client."
                    )

        if client:
            # Check owner of client
            if active_org and client.organization == active_org:
                pass
            elif user and client.user != user:
                raise serializers.ValidationError(
                    "You do not have permission to access the selected client."
                )

        return attrs


class YTOSerializer(serializers.ModelSerializer):
    bill_number = serializers.SerializerMethodField()
    bs_date = serializers.SerializerMethodField()
    client_name = serializers.SerializerMethodField()

    class Meta:
        model = YtoClaim
        fields = "__all__"

    def get_bill_number(self, obj):
        return obj.invoice.bill_number if obj.invoice else None

    def get_bs_date(self, obj):
        return obj.invoice.bs_date if obj.invoice else None

    def get_client_name(self, obj):
        return obj.invoice.client.client_name if obj.invoice else None


class SupportSerializer(serializers.ModelSerializer):
    class Meta:
        model = Support
        fields = "__all__"
