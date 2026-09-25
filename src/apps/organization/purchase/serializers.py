from rest_framework import serializers
from apps.organization.purchase.models import (
    Product,
    PurchaseOrder,
    Category,
    Supplier,
    PurchaseOrderProduct,
    Payment,
)


class ProductSerialier(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)

    class Meta:
        model = Product
        fields = "__all__"
        read_only_fields = ["user", "organization"]


class CategoriesSerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = "__all__"


# PurchaseOrderProductSerializer
class PurchaseOrderProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = PurchaseOrderProduct
        fields = "__all__"


class PurchaseOrderProductForResposeSerializer(serializers.ModelSerializer):
    product = ProductSerialier(read_only=True)

    class Meta:
        model = PurchaseOrderProduct
        fields = "__all__"


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        db_table = "supplier"
        fields = "__all__"
        read_only_fields = ["user", "organization"]


class PurchaseOrderSerializer(serializers.ModelSerializer):
    category = CategoriesSerializer(read_only=True)

    class Meta:
        model = PurchaseOrder
        fields = "__all__"


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        db_table = "purchase_payment"
        fields = "__all__"


class PurchaseOrderForPOResponseSerializer(serializers.ModelSerializer):
    products = PurchaseOrderProductForResposeSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)

    class Meta:
        model = PurchaseOrder
        fields = "__all__"
