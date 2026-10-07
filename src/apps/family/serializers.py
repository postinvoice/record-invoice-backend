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
    FamilyLiability,
    FamilyLiabilityPayment,
)


class FamilySerializer(serializers.ModelSerializer):
    members_count = serializers.SerializerMethodField()

    class Meta:
        model = Family
        fields = [
            "id",
            "name",
            "description",
            "created_at",
            "updated_at",
            "members_count",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "members_count"]

    def get_members_count(self, obj):
        return obj.members.count()


class FamilyCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = FamilyCategory
        fields = "__all__"



class FamilyMemberSerializer(serializers.ModelSerializer):
    family_name = serializers.CharField(source="family.name", read_only=True)
    is_self = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = FamilyMember
        fields = [
            "id",
            "family",
            "family_name",
            "user",
            "member_user",
            "name",
            "relation",
            "date_of_birth",
            "phone",
            "email",
            "is_dependent",
            "is_self",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
            "family_name",
            "user",
            "is_self",
        ]
        extra_kwargs = {
            "user": {"required": False, "allow_null": True},
            "member_user": {"required": False, "allow_null": True},
        }

    def get_is_self(self, obj):
        request = self.context.get("request")
        if not request or not getattr(request, "user", None) or not request.user.is_authenticated:
            return False
        user = request.user
        if obj.member_user_id == user.id:
            return True
        user_email = (
            user.email.strip().lower()
            if getattr(user, "email", None) and user.email.strip()
            else None
        )
        if user_email and obj.email and obj.email.strip().lower() == user_email:
            return True
        if (
            obj.user_id == user.id
            and obj.relation == "HEAD"
            and not obj.email
        ):
            return True
        return False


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
            "current_value",
            "deduct_from_salary",
            "status",
            "sale_amount",
            "sale_date",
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
        ]

    def get_user_name(self, obj):
        if obj.user:
            return obj.user.first_name or obj.user.username
        return None


    def get_spent(self, obj):
        total = FamilyExpense.objects.filter(
            family__members__user=obj.user,
            category__name__iexact=obj.category,
            expense_date__startswith=obj.month,
        ).filter(
            models.Q(scope="SHARED") | models.Q(paid_by__user=obj.user) | models.Q(paid_by__member_user=obj.user)
        ).distinct().aggregate(total=models.Sum("amount"))["total"]
        return total or 0

    def get_remaining(self, obj):
        return obj.limit_amount - self.get_spent(obj)
class FamilyLiabilitySerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.name", read_only=True)
    total_paid = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    accrued_interest = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    outstanding_balance = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    interest_breakdown = serializers.JSONField(read_only=True)

    projected_yearly_interest = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    projected_monthly_interest = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    projected_schedule = serializers.JSONField(read_only=True)

    class Meta:
        model = FamilyLiability
        fields = [
            "id", "user", "family", "member", "member_name", "name", "lender_name",
            "liability_type", "principal_amount", "interest_rate", "interest_type",
            "interest_period", "start_date", "due_date", "status", "description",
            "is_private", "created_at", "updated_at",
            "total_paid", "accrued_interest", "outstanding_balance", "interest_breakdown",
            "projected_yearly_interest", "projected_monthly_interest", "projected_schedule"
        ]
        read_only_fields = ["id", "user", "created_at", "updated_at"]

class FamilyLiabilityPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = FamilyLiabilityPayment
        fields = "__all__"
        read_only_fields = ["id", "created_at"]
