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

    def validate(self, attrs):
        request = self.context.get("request")
        if request and request.user and not self.instance:
            user = request.user
            user_email = user.email.strip().lower() if getattr(user, "email", None) and user.email.strip() else None
            q = models.Q(created_by=user)
            if user_email:
                q |= models.Q(created_by__email__iexact=user_email)
            if Family.objects.filter(q).exists():
                raise serializers.ValidationError({"detail": "One email/user can create only one family account."})
        return attrs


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
        read_only_fields = ["id", "created_at", "updated_at", "family_name"]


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
    gain_loss = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)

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
            "gain_loss",
            "start_date",
            "is_private",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "member_name", "gain_loss"]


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
    received_by_name = serializers.CharField(source="received_by.name", read_only=True)

    class Meta:
        model = FamilyIncome
        fields = [
            "id",
            "family",
            "category",
            "category_name",
            "name",
            "description",
            "amount",
            "income_date",
            "income_bs_date",
            "received_by",
            "received_by_name",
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
            "received_by_name",
            "income_bs_date",
        ]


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