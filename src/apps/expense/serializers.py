from rest_framework import serializers
from apps.expense.models import Expense, Category


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = "__all__"


class ExpenseSerializer(serializers.ModelSerializer):
    category_name = serializers.SerializerMethodField()
    category_type = serializers.SerializerMethodField()

    class Meta:
        model = Expense
        fields = "__all__"

    def get_category_name(self, obj):
        return obj.category.name if obj.category else None

    def get_category_type(self, obj):
        return obj.category.category_type if obj.category else None
