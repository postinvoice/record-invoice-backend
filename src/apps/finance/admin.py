from django.contrib import admin
from apps.finance.models import Party, LiabilityCategory, Liability, LiabilityPayment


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

