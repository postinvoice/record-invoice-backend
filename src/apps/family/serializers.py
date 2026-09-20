from rest_framework import serializers
from django.db import models
from apps.family.models import (
    FamilyMember,
    FamilyTransaction,
    FamilyInvestment,
    FamilyBudget,
    FamilyCategory,
)


class FamilyCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = FamilyCategory
        fields = "__all__"



class FamilyMemberSerializer(serializers.ModelSerializer):
    class Meta:
        model = FamilyMember
        fields = [
            "id",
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
        read_only_fields = ["id", "created_at", "updated_at"]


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

    def get_spent(self, obj):
        total = FamilyTransaction.objects.filter(
            organization=obj.organization,
            transaction_type="EXPENSE",
            category__iexact=obj.category,
            transaction_date__startswith=obj.month,
            is_private=False,
        ).aggregate(total=models.Sum("amount"))["total"]
        return total or 0

    def get_remaining(self, obj):
        return obj.limit_amount - self.get_spent(obj)