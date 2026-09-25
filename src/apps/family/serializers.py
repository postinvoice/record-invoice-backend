from rest_framework import serializers
from django.db import models
from apps.family.models import (
    Family,
    FamilyMember,
    FamilyTransaction,
    FamilyInvestment,
    FamilyBudget,
    FamilyCategory,
    FamilyExpense,
    FamilyIncome,
)


class FamilySerializer(serializers.ModelSerializer):
    members_count = serializers.SerializerMethodField()

    class Meta:
        model = Family
        fields = [
            "id",
            "name",
            "description",
            "created_by",
            "created_at",
            "updated_at",
            "members_count",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "members_count", "created_by"]

    def get_members_count(self, obj):
        return obj.members.count()


class FamilyCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = FamilyCategory
        fields = "__all__"



class FamilyMemberSerializer(serializers.ModelSerializer):
    family_name = serializers.CharField(source="family.name", read_only=True)

    class Meta:
        model = FamilyMember
        fields = [
            "id",
            "family",
            "family_name",
            "user",
            "member_user",
            "created_by",
            "name",
            "relation",
            "date_of_birth",
            "phone",
            "email",
            "is_dependent",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "family_name", "user", "created_by"]
        extra_kwargs = {
            "user": {"required": False, "allow_null": True},
            "member_user": {"required": False, "allow_null": True},
            "created_by": {"required": False, "allow_null": True},
        }


class FamilyTransactionSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.name", read_only=True)
    paid_by_name = serializers.CharField(source="paid_by.name", read_only=True)

    class Meta:
        model = FamilyTransaction
        fields = [
            "id",
            "member",
            "member_name",
            "paid_by",
            "paid_by_name",
            "transaction_type",
            "category",
            "amount",
            "transaction_date",
            "transaction_bs_date",
            "payment_method",
            "scope",
            "is_private",
            "notes",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "member_name",
            "paid_by_name",
            "transaction_bs_date",
        ]


class FamilyInvestmentSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.name", read_only=True)

    class Meta:
        model = FamilyInvestment
        fields = [
            "id",
            "member",
            "member_name",
            "name",
            "investment_type",
            "invested_amount",
            "deduct_from_salary",
            "start_date",
            "is_private",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "member_name"]


class FamilyBudgetSerializer(serializers.ModelSerializer):
    spent = serializers.SerializerMethodField()
    remaining = serializers.SerializerMethodField()

    class Meta:
        model = FamilyBudget
        fields = [
            "id",
            "month",
            "category",
            "limit_amount",
            "spent",
            "remaining",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "spent", "remaining"]


class FamilyExpenseSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    paid_by_name = serializers.CharField(source="paid_by.name", read_only=True)

    class Meta:
        model = FamilyExpense
        fields = [
            "id",
            "family",
            "category",
            "category_name",
            "name",
            "description",
            "amount",
            "expense_date",
            "expense_bs_date",
            "paid_by",
            "paid_by_name",
            "payment_method",
            "scope",
            "is_private",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
            "category_name",
            "paid_by_name",
            "expense_bs_date",
        ]


class FamilyIncomeSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    user_name = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = FamilyIncome
        fields = [
            "id",
            "family",
            "user",
            "user_name",
            "email",
            "category",
            "category_name",
            "name",
            "description",
            "amount",
            "income_date",
            "income_bs_date",
            "payment_method",
            "scope",
            "is_private",
            "notes",
            "created_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
            "category_name",
            "user_name",
            "income_bs_date",
            "created_by",
        ]

    def get_user_name(self, obj):
        if obj.user:
            return obj.user.first_name or obj.user.username
        if obj.created_by:
            return obj.created_by.first_name or obj.created_by.username
        return None


class FamilyBudgetSerializer(serializers.ModelSerializer):
    spent = serializers.SerializerMethodField()
    remaining = serializers.SerializerMethodField()

    class Meta:
        model = FamilyBudget
        fields = [
            "id",
            "month",
            "category",
            "limit_amount",
            "spent",
            "remaining",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "spent", "remaining"]

    def get_spent(self, obj):
        total = FamilyExpense.objects.filter(
            family__members__user=obj.user,
            category__name__iexact=obj.category,
            expense_date__startswith=obj.month,
        ).aggregate(total=models.Sum("amount"))["total"]
        return total or 0

    def get_remaining(self, obj):
        return obj.limit_amount - self.get_spent(obj)