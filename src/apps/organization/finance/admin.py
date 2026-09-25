from django.contrib import admin
from apps.organization.finance.models import (
    Party,
    LiabilityCategory,
    Liability,
    LiabilityPayment,
    AssetCategory,
    FixedAsset,
    AssetDepreciation,
)


@admin.register(Party)
class PartyAdmin(admin.ModelAdmin):
    list_display = ["name", "is_customer", "is_supplier", "is_bank", "phone", "email"]
    search_fields = ["name", "email", "phone"]


@admin.register(LiabilityCategory)
class LiabilityCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "color", "user", "created_at"]
    search_fields = ["name"]


class LiabilityPaymentInline(admin.TabularInline):
    model = LiabilityPayment
    extra = 0
    fields = ["amount", "payment_date", "payment_method", "note"]


@admin.register(Liability)
class LiabilityAdmin(admin.ModelAdmin):
    list_display = [
        "name", "liability_type", "category", "lender_name",
        "principal_amount", "interest_rate", "interest_type",
        "interest_period", "start_date", "due_date", "status",
    ]
    list_filter = ["liability_type", "status", "interest_type", "interest_period"]
    search_fields = ["name", "lender_name"]
    inlines = [LiabilityPaymentInline]
    readonly_fields = ["created_at", "updated_at"]


@admin.register(LiabilityPayment)
class LiabilityPaymentAdmin(admin.ModelAdmin):
    list_display = ["liability", "amount", "payment_date", "payment_method", "created_at"]
    list_filter = ["payment_method"]
    search_fields = ["liability__name"]


# ---------------------------------------------------------------------------
# Fixed Assets Admin
# ---------------------------------------------------------------------------


@admin.register(AssetCategory)
class AssetCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "depreciation_method", "default_useful_life_years", "organization", "created_at"]
    list_filter = ["depreciation_method"]
    search_fields = ["name", "code"]


class AssetDepreciationInline(admin.TabularInline):
    model = AssetDepreciation
    extra = 0
    fields = ["period_date", "fiscal_year", "depreciation_amount", "accumulated_depreciation", "book_value_after", "notes"]


@admin.register(FixedAsset)
class FixedAssetAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "asset_code",
        "category",
        "purchase_cost",
        "purchase_date",
        "depreciation_method",
        "status",
        "organization",
    ]
    list_filter = ["status", "depreciation_method", "category"]
    search_fields = ["name", "asset_code", "serial_number", "location", "assigned_to"]
    inlines = [AssetDepreciationInline]
    readonly_fields = ["created_at", "updated_at"]


@admin.register(AssetDepreciation)
class AssetDepreciationAdmin(admin.ModelAdmin):
    list_display = ["asset", "period_date", "fiscal_year", "depreciation_amount", "accumulated_depreciation", "book_value_after"]
    list_filter = ["period_date", "fiscal_year"]
    search_fields = ["asset__name", "fiscal_year"]


