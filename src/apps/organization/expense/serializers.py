from rest_framework import serializers
from apps.organization.expense.models import Expense, Income, Category, ExpenseScope
from apps.family.models import Family
from django.conf import settings


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = "__all__"


class FamilyMinimalSerializer(serializers.ModelSerializer):
    class Meta:
        model = Family
        fields = ["id", "name"]


class UserMinimalSerializer(serializers.ModelSerializer):
    class Meta:
        model = settings.AUTH_USER_MODEL
        fields = ["id", "username", "name"]


class ExpenseSerializer(serializers.ModelSerializer):
    category_name = serializers.SerializerMethodField()
    category_type = serializers.SerializerMethodField()
    family_detail = FamilyMinimalSerializer(source="family", read_only=True)
    paid_by_detail = UserMinimalSerializer(source="paid_by", read_only=True)

    class Meta:
        model = Expense
        fields = "__all__"
        read_only_fields = ["user", "organization", "bs_date"]

    def get_category_name(self, obj):
        return obj.category.name if obj.category else None

    def get_category_type(self, obj):
        return obj.category.category_type if obj.category else None

    def validate(self, attrs):
        scope = attrs.get("scope", getattr(self.instance, "scope", ExpenseScope.PERSONAL))
        family = attrs.get("family", getattr(self.instance, "family", None))

        if scope == ExpenseScope.SHARED and not family:
            raise serializers.ValidationError({"family": "Family is required for shared expenses."})
        if scope == ExpenseScope.PERSONAL and family:
            raise serializers.ValidationError({"family": "Family must be null for personal expenses."})

        return attrs


class IncomeSerializer(serializers.ModelSerializer):
    category_name = serializers.SerializerMethodField()
    category_type = serializers.SerializerMethodField()
    family_detail = FamilyMinimalSerializer(source="family", read_only=True)
    received_by_detail = UserMinimalSerializer(source="received_by", read_only=True)

    class Meta:
        model = Income
        fields = "__all__"
        read_only_fields = ["user", "organization", "bs_date"]

    def get_category_name(self, obj):
        return obj.category.name if obj.category else None

    def get_category_type(self, obj):
        return obj.category.category_type if obj.category else None

    def validate(self, attrs):
        scope = attrs.get("scope", getattr(self.instance, "scope", ExpenseScope.PERSONAL))
        family = attrs.get("family", getattr(self.instance, "family", None))

        if scope == ExpenseScope.SHARED and not family:
            raise serializers.ValidationError({"family": "Family is required for shared income."})
        if scope == ExpenseScope.PERSONAL and family:
            raise serializers.ValidationError({"family": "Family must be null for personal income."})

        return attrs
