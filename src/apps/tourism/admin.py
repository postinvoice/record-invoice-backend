from django.contrib import admin
from .models import TourismAccount, TourismMember, TourismInvite, TourismExpense, TourismPlace, UserLocationTrack, TrekRoute


@admin.register(TourismAccount)
class TourismAccountAdmin(admin.ModelAdmin):
    list_display  = ("name", "account_type", "created_by", "is_verified", "is_active", "archive", "created_at")
    list_filter   = ("account_type", "is_verified", "is_active", "archive")
    search_fields = ("name", "email", "ntb_license_number", "created_by__username")
    ordering      = ("-created_at",)


@admin.register(TourismMember)
class TourismMemberAdmin(admin.ModelAdmin):
    list_display  = ("user", "tourism_account", "role", "source_type", "created_at")
    list_filter   = ("role", "source_type")
    search_fields = ("user__username", "tourism_account__name", "display_name")
    ordering      = ("-created_at",)


@admin.register(TourismInvite)
class TourismInviteAdmin(admin.ModelAdmin):
    list_display  = ("email", "tourism_account", "role", "status", "invited_by", "expires_at")
    list_filter   = ("status", "role")
    search_fields = ("email", "tourism_account__name", "invited_by__username", "token")
    ordering      = ("-created_at",)


@admin.register(TourismExpense)
class TourismExpenseAdmin(admin.ModelAdmin):
    list_display  = ("title", "tourism_account", "category", "amount", "currency", "expense_date", "is_shared")
    list_filter   = ("category", "currency", "is_shared")
    search_fields = ("title", "tourism_account__name", "recorded_by__username")
    ordering      = ("-expense_date",)


@admin.register(TourismPlace)
class TourismPlaceAdmin(admin.ModelAdmin):
    list_display  = ("name", "place_type", "settlement", "region", "elevation", "rating", "price_range", "is_active")
    list_filter   = ("place_type", "region", "is_active", "has_wifi", "has_hot_shower")
    search_fields = ("name", "settlement", "region", "phone", "description")
    ordering      = ("region", "settlement", "name")


@admin.register(UserLocationTrack)
class UserLocationTrackAdmin(admin.ModelAdmin):
    list_display  = ("user", "latitude", "longitude", "speed", "recorded_at")
    ordering      = ("-recorded_at",)


@admin.register(TrekRoute)
class TrekRouteAdmin(admin.ModelAdmin):
    list_display  = ("name", "code", "region", "destination_name", "destination_elevation", "is_active", "updated_at")
    list_filter   = ("region", "is_active")
    search_fields = ("name", "code", "region", "destination_name")
    ordering      = ("code",)
