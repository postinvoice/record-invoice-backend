from rest_framework import serializers
from apps.finance.models import Party, LiabilityCategory, Liability, LiabilityPayment


class PartySerializer(serializers.ModelSerializer):
    class Meta:
        model = Party
        fields = "__all__"
        read_only_fields = ["user", "organization"]


class LiabilityCategorySerializer(serializers.ModelSerializer):
    liabilities_count = serializers.SerializerMethodField()

    class Meta:
        model = LiabilityCategory
        fields = [
            "id", "name", "description", "color", "created_at",
            "liabilities_count",
        ]
        read_only_fields = ["id", "created_at", "user", "organization"]

    def get_liabilities_count(self, obj):
        return obj.liabilities.count()


class LiabilityPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = LiabilityPayment
        fields = [
            "id", "liability", "amount", "payment_date",
            "payment_method", "note", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class LiabilitySerializer(serializers.ModelSerializer):
    # Computed / read-only financial fields
    accrued_interest = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True
    )
    outstanding_balance = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True
    )
    total_paid = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True
    )

    # Display helpers
    category_name = serializers.SerializerMethodField()
    category_color = serializers.SerializerMethodField()
    party_name = serializers.SerializerMethodField()

    # Nested recent payments (last 5 for list view)
    recent_payments = serializers.SerializerMethodField()

    class Meta:
        model = Liability
        fields = [
            "id", "name", "lender_name", "liability_type",
            "category", "category_name", "category_color",
            "party", "party_name",
            "principal_amount", "interest_rate", "interest_type", "interest_period",
            "start_date", "due_date", "status", "description",
            "accrued_interest", "outstanding_balance", "total_paid",
            "recent_payments",
            "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "accrued_interest", "outstanding_balance", "total_paid",
            "created_at", "updated_at",
        ]

    def get_category_name(self, obj):
        return obj.category.name if obj.category else None

    def get_category_color(self, obj):
        return obj.category.color if obj.category else None

    def get_party_name(self, obj):
        return obj.party.name if obj.party else None

    def get_recent_payments(self, obj):
        payments = obj.payments.order_by("-payment_date")[:5]
        return LiabilityPaymentSerializer(payments, many=True).data
