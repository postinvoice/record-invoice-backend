from rest_framework import serializers
from apps.organization.finance.models import (
    Party,
    LiabilityCategory,
    Liability,
    LiabilityPayment,
    AssetCategory,
    FixedAsset,
    AssetDepreciation,
)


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

    projected_yearly_interest = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    projected_monthly_interest = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = Liability
        fields = [
            "id", "name", "lender_name", "liability_type",
            "category", "category_name", "category_color",
            "party", "party_name",
            "principal_amount", "interest_rate", "interest_type", "interest_period",
            "start_date", "due_date", "status", "description",
            "accrued_interest", "outstanding_balance", "total_paid",
            "projected_yearly_interest", "projected_monthly_interest",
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


# ---------------------------------------------------------------------------
# Fixed Asset Serializers
# ---------------------------------------------------------------------------


class AssetCategorySerializer(serializers.ModelSerializer):
    assets_count = serializers.SerializerMethodField()
    total_asset_cost = serializers.SerializerMethodField()
    total_book_value = serializers.SerializerMethodField()

    class Meta:
        model = AssetCategory
        fields = [
            "id",
            "name",
            "code",
            "description",
            "color",
            "depreciation_method",
            "default_useful_life_years",
            "default_depreciation_rate",
            "assets_count",
            "total_asset_cost",
            "total_book_value",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "user", "organization"]

    def get_assets_count(self, obj):
        return obj.assets.count()

    def get_total_asset_cost(self, obj):
        from django.db.models import Sum
        val = obj.assets.aggregate(total=Sum("purchase_cost"))["total"]
        return val or 0

    def get_total_book_value(self, obj):
        return sum(asset.current_book_value for asset in obj.assets.all())


class AssetDepreciationSerializer(serializers.ModelSerializer):
    class Meta:
        model = AssetDepreciation
        fields = [
            "id",
            "asset",
            "period_date",
            "fiscal_year",
            "depreciation_amount",
            "accumulated_depreciation",
            "book_value_after",
            "notes",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class FixedAssetSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    category_color = serializers.CharField(source="category.color", read_only=True)
    party_name = serializers.CharField(source="party.name", read_only=True)

    # Computed valuation fields
    effective_depreciation_rate = serializers.DecimalField(
        max_digits=7, decimal_places=4, read_only=True
    )
    accumulated_depreciation = serializers.DecimalField(
        max_digits=15, decimal_places=2, read_only=True
    )
    current_book_value = serializers.DecimalField(
        max_digits=15, decimal_places=2, read_only=True
    )
    total_cost_with_vat = serializers.DecimalField(
        max_digits=15, decimal_places=2, read_only=True
    )
    is_warranty_active = serializers.BooleanField(read_only=True)

    # Recent depreciations (last 5)
    recent_depreciations = serializers.SerializerMethodField()

    class Meta:
        model = FixedAsset
        fields = [
            "id",
            "name",
            "asset_code",
            "serial_number",
            "category",
            "category_name",
            "category_color",
            "party",
            "party_name",
            "purchase_date",
            "purchase_cost",
            "is_vatable",
            "vat_rate",
            "vat_amount",
            "total_cost_with_vat",
            "salvage_value",
            "useful_life_years",
            "depreciation_method",
            "depreciation_rate",
            "effective_depreciation_rate",
            "accumulated_depreciation",
            "current_book_value",
            "status",
            "disposal_date",
            "disposal_amount",
            "location",
            "assigned_to",
            "warranty_expiry_date",
            "is_warranty_active",
            "description",
            "recent_depreciations",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "effective_depreciation_rate",
            "accumulated_depreciation",
            "current_book_value",
            "total_cost_with_vat",
            "is_warranty_active",
            "created_at",
            "updated_at",
            "user",
            "organization",
        ]

    def get_recent_depreciations(self, obj):
        depreciations = obj.depreciations.order_by("-period_date")[:5]
        return AssetDepreciationSerializer(depreciations, many=True).data

