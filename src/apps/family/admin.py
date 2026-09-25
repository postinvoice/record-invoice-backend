from django.contrib import admin
from apps.family.models import (
    FamilyMember,
    FamilyTransaction,
    FamilyInvestment,
    FamilyBudget,
)


@admin.register(FamilyMember)
class FamilyMemberAdmin(admin.ModelAdmin):
    list_display = ["name", "relation", "user", "is_dependent"]
    search_fields = ["name", "email", "phone"]


@admin.register(FamilyTransaction)
class FamilyTransactionAdmin(admin.ModelAdmin):
    list_display = ["transaction_type", "category", "amount", "transaction_date", "user"]
    list_filter = ["transaction_type", "category"]


@admin.register(FamilyInvestment)
class FamilyInvestmentAdmin(admin.ModelAdmin):
    list_display = ["name", "investment_type", "invested_amount", "deduct_from_salary", "user"]
    list_filter = ["investment_type", "deduct_from_salary"]


@admin.register(FamilyBudget)
class FamilyBudgetAdmin(admin.ModelAdmin):
    list_display = ["category", "month", "limit_amount", "user"]
    list_filter = ["month"]