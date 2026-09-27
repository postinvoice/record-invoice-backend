"""
apps/tourism/serializers.py

DRF serializers for the Tourism shared-account feature.
"""

from rest_framework import serializers

from .models import TourismAccount, TourismExpense, TourismInvite, TourismMember


# ---------------------------------------------------------------------------
# TourismAccount
# ---------------------------------------------------------------------------

class TourismAccountSerializer(serializers.ModelSerializer):
    member_count     = serializers.SerializerMethodField()
    account_type_display = serializers.CharField(
        source="get_account_type_display", read_only=True
    )

    class Meta:
        model  = TourismAccount
        fields = [
            "id",
            "name",
            "description",
            "account_type",
            "account_type_display",
            "ntb_license_number",
            "taan_registered",
            "agency_pan_number",
            "email",
            "phone_primary",
            "website",
            "address",
            "city",
            "country",
            "specializations",
            "is_verified",
            "is_active",
            "archive",
            "member_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "is_verified", "created_at", "updated_at"]

    def get_member_count(self, obj):
        return obj.members.count()

    def create(self, validated_data):
        request = self.context.get("request")
        user = request.user if request else None
        account = TourismAccount.objects.create(created_by=user, **validated_data)
        # Auto-add creator as OWNER member
        if user:
            TourismMember.objects.get_or_create(
                tourism_account=account,
                user=user,
                defaults={
                    "role": "OWNER",
                    "source_type": "DIRECT",
                    "display_name": user.name or user.username,
                },
            )
        return account


# ---------------------------------------------------------------------------
# TourismMember
# ---------------------------------------------------------------------------

class TourismMemberSerializer(serializers.ModelSerializer):
    username         = serializers.CharField(source="user.username", read_only=True)
    email            = serializers.CharField(source="user.email", read_only=True)
    profile_picture  = serializers.CharField(source="user.profile_picture", read_only=True)
    role_display     = serializers.CharField(source="get_role_display", read_only=True)
    source_display   = serializers.CharField(source="get_source_type_display", read_only=True)

    class Meta:
        model  = TourismMember
        fields = [
            "id",
            "tourism_account",
            "user",
            "username",
            "email",
            "profile_picture",
            "role",
            "role_display",
            "source_type",
            "source_display",
            "display_name",
            "phone",
            "passport_number",
            "nationality",
            "insurance_policy",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "username",
            "email",
            "profile_picture",
            "role_display",
            "source_display",
            "created_at",
            "updated_at",
        ]


# ---------------------------------------------------------------------------
# TourismInvite
# ---------------------------------------------------------------------------

class TourismInviteSerializer(serializers.ModelSerializer):
    is_expired  = serializers.SerializerMethodField()
    is_pending  = serializers.SerializerMethodField()
    inviter_name = serializers.CharField(
        source="invited_by.name", read_only=True
    )
    account_name = serializers.CharField(
        source="tourism_account.name", read_only=True
    )

    class Meta:
        model  = TourismInvite
        fields = [
            "id",
            "tourism_account",
            "account_name",
            "email",
            "role",
            "token",
            "invited_by",
            "inviter_name",
            "status",
            "message",
            "created_at",
            "expires_at",
            "accepted_at",
            "is_expired",
            "is_pending",
        ]
        read_only_fields = [
            "id",
            "token",
            "invited_by",
            "inviter_name",
            "account_name",
            "status",
            "created_at",
            "expires_at",
            "accepted_at",
            "is_expired",
            "is_pending",
        ]

    def get_is_expired(self, obj):
        return obj.is_expired()

    def get_is_pending(self, obj):
        return obj.is_pending()


class CreateTourismInviteSerializer(serializers.Serializer):
    """Used when an owner/admin sends an invite."""
    email   = serializers.EmailField()
    role    = serializers.ChoiceField(choices=TourismInvite.ROLE_CHOICES, default="MEMBER")
    message = serializers.CharField(required=False, allow_blank=True)

    def validate_email(self, value):
        return value.strip().lower()


# ---------------------------------------------------------------------------
# TourismExpense
# ---------------------------------------------------------------------------

class TourismExpenseSerializer(serializers.ModelSerializer):
    recorded_by_name   = serializers.CharField(
        source="recorded_by.name", read_only=True
    )
    paid_by_name       = serializers.CharField(
        source="paid_by_member.display_name", read_only=True, default=None
    )
    category_display   = serializers.CharField(
        source="get_category_display", read_only=True
    )

    class Meta:
        model  = TourismExpense
        fields = [
            "id",
            "tourism_account",
            "recorded_by",
            "recorded_by_name",
            "paid_by_member",
            "paid_by_name",
            "title",
            "category",
            "category_display",
            "amount",
            "currency",
            "expense_date",
            "receipt_url",
            "notes",
            "is_shared",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "recorded_by",
            "recorded_by_name",
            "paid_by_name",
            "category_display",
            "created_at",
            "updated_at",
        ]

    def create(self, validated_data):
        request = self.context.get("request")
        validated_data["recorded_by"] = request.user
        return super().create(validated_data)


# ---------------------------------------------------------------------------
# Lightweight list serializer for user profile exposure
# ---------------------------------------------------------------------------

class TourismAccountMiniSerializer(serializers.ModelSerializer):
    account_type_display = serializers.CharField(
        source="get_account_type_display", read_only=True
    )
    member_count = serializers.SerializerMethodField()
    my_role = serializers.SerializerMethodField()

    class Meta:
        model  = TourismAccount
        fields = [
            "id",
            "name",
            "account_type",
            "account_type_display",
            "member_count",
            "my_role",
            "is_active",
        ]

    def get_member_count(self, obj):
        return obj.members.count()

    def get_my_role(self, obj):
        request = self.context.get("request")
        if not request:
            return None
        member = obj.members.filter(user=request.user).first()
        return member.role if member else None


# ---------------------------------------------------------------------------
# TourismPlace & Proximity
# ---------------------------------------------------------------------------

from .models import TourismPlace, UserLocationTrack, TrekRoute


class TourismPlaceSerializer(serializers.ModelSerializer):
    place_type_display = serializers.CharField(
        source="get_place_type_display", read_only=True
    )
    category = serializers.SerializerMethodField()
    distance_km = serializers.FloatField(read_only=True, required=False)
    distance_formatted = serializers.CharField(read_only=True, required=False)
    estimated_walk_minutes = serializers.IntegerField(read_only=True, required=False)

    def get_category(self, obj):
        return obj.place_type.lower() if obj.place_type else "hotel"

    class Meta:
        model = TourismPlace
        fields = [
            "id",
            "name",
            "place_type",
            "place_type_display",
            "category",
            "sub_type",
            "region",
            "settlement",
            "city",
            "district",
            "address",
            "elevation",
            "latitude",
            "longitude",
            "phone",
            "emergency_phone",
            "email",
            "website",
            "opening_hours",
            "operator",
            "network",
            "wheelchair",
            "emergency",
            "price_range",
            "rating",
            "has_wifi",
            "has_hot_shower",
            "has_heating",
            "has_charging",
            "description",
            "image_url",
            "source",
            "osm_id",
            "raw_tags",
            "is_active",
            "distance_km",
            "distance_formatted",
            "estimated_walk_minutes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class UserLocationTrackSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserLocationTrack
        fields = [
            "id",
            "user",
            "tourism_account",
            "latitude",
            "longitude",
            "altitude",
            "speed",
            "heading",
            "recorded_at",
        ]
        read_only_fields = ["id", "user", "recorded_at"]


class TrekRouteSerializer(serializers.ModelSerializer):
    startPoint = serializers.SerializerMethodField()
    destination = serializers.SerializerMethodField()

    class Meta:
        model = TrekRoute
        fields = [
            "id",
            "code",
            "name",
            "region",
            "start_point_name",
            "start_latitude",
            "start_longitude",
            "destination_name",
            "destination_elevation",
            "icon",
            "description",
            "is_active",
            "startPoint",
            "destination",
            "updated_at",
        ]
        read_only_fields = ["id", "updated_at"]

    def get_startPoint(self, obj):
        return {
            "name": obj.start_point_name,
            "lat": obj.start_latitude,
            "lon": obj.start_longitude,
        }

    def get_destination(self, obj):
        return {
            "name": obj.destination_name,
            "elevation": obj.destination_elevation,
        }
