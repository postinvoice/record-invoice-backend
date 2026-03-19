from rest_framework import serializers

from .models import (
    Product,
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


class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = "__all__"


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

        expected = quantity * rate
        if expected - row_total != 0:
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


class CreditNoteSerializer(serializers.ModelSerializer):
    bill_number = serializers.SerializerMethodField()
    bs_date = serializers.SerializerMethodField()
    client_name = serializers.SerializerMethodField()

    class Meta:
        model = CreditNote
        fields = "__all__"

    def get_bill_number(self, obj):
        return obj.invoice.bill_number if obj.invoice else None

    def get_bs_date(self, obj):
        return obj.invoice.bs_date if obj.invoice else None

    def get_client_name(self, obj):
        return obj.invoice.client.client_name if obj.invoice else None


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


class CreditNoteProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = CreditNoteProduct
        fields = "__all__"
