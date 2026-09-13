from django.contrib import admin
from apps.friends.models import (
    FriendGroup,
    FriendMember,
    FriendExpense,
    FriendSettlement,
)


@admin.register(FriendGroup)
class FriendGroupAdmin(admin.ModelAdmin):
    list_display = ["name", "organization", "created_by"]
    search_fields = ["name"]


@admin.register(FriendMember)
class FriendMemberAdmin(admin.ModelAdmin):
    list_display = ["name", "group", "phone", "email", "is_active"]
    search_fields = ["name", "email", "phone"]
    list_filter = ["is_active", "group"]


@admin.register(FriendExpense)
class FriendExpenseAdmin(admin.ModelAdmin):
    list_display = [
        "description",
        "group",
        "paid_by",
        "amount",
        "category",
        "expense_date",
    ]
    list_filter = ["category", "split_type", "group"]


@admin.register(FriendSettlement)
class FriendSettlementAdmin(admin.ModelAdmin):
    list_display = ["group", "from_friend", "to_friend", "amount", "settlement_date"]
    list_filter = ["group"]
