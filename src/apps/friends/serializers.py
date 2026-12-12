from decimal import Decimal

from rest_framework import serializers

from apps.friends.models import (
    FriendGroup,
    FriendMember,
    FriendInvitation,
    FriendExpense,
    FriendExpenseShare,
    FriendSettlement,
)


class FriendGroupSerializer(serializers.ModelSerializer):
    member_count = serializers.SerializerMethodField()
    expense_total = serializers.SerializerMethodField()

    class Meta:
        model = FriendGroup
        fields = [
            "id",
            "name",
            "description",
            "member_count",
            "expense_total",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "member_count", "expense_total"]

    def get_member_count(self, obj):
        return obj.members.filter(is_active=True).count()

    def get_expense_total(self, obj):
        total = 0
        for expense in obj.expenses.all():
            total += expense.amount
        return total


class FriendInvitationSerializer(serializers.ModelSerializer):
    group_name = serializers.CharField(source="group.name", read_only=True)
    invited_by_name = serializers.CharField(source="invited_by.name", read_only=True)

    class Meta:
        model = FriendInvitation
        fields = [
            "id",
            "group",
            "group_name",
            "email",
            "invited_by",
            "invited_by_name",
            "invited_user",
            "token",
            "status",
            "message",
            "created_at",
            "accepted_at",
            "expires_at",
        ]
        read_only_fields = [
            "id", "created_at", "accepted_at", "token", "status", 
            "group_name", "invited_by_name", "invited_by", "invited_user"
        ]
        extra_kwargs = {
            "invited_by": {"required": False, "allow_null": True},
            "invited_user": {"required": False, "allow_null": True},
        }


class FriendMemberSerializer(serializers.ModelSerializer):
    group_name = serializers.CharField(source="group.name", read_only=True)
    member_user_name = serializers.CharField(source="member_user.name", read_only=True)
    member_user_email = serializers.CharField(source="member_user.email", read_only=True)
    has_account = serializers.SerializerMethodField()
    invitation_status = serializers.SerializerMethodField()
    paid_total = serializers.SerializerMethodField()
    owed_total = serializers.SerializerMethodField()

    class Meta:
        model = FriendMember
        fields = [
            "id",
            "group",
            "group_name",
            "user",
            "member_user",
            "member_user_name",
            "member_user_email",
            "has_account",
            "invitation_status",
            "created_by",
            "name",
            "phone",
            "email",
            "is_active",
            "notes",
            "paid_total",
            "owed_total",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "user",
            "member_user",
            "created_by",
            "created_at",
            "updated_at",
            "group_name",
            "member_user_name",
            "member_user_email",
            "has_account",
            "invitation_status",
            "paid_total",
            "owed_total",
        ]
        # Disable DRF's auto-generated UniqueTogetherValidator on (group, member_user),
        # which otherwise forces member_user to be required even for non-account friends.
        validators = []
        extra_kwargs = {
            "user": {"required": False, "allow_null": True},
            "member_user": {"required": False, "allow_null": True},
            "created_by": {"required": False, "allow_null": True},
        }

    def get_has_account(self, obj):
        return obj.member_user_id is not None

    def get_invitation_status(self, obj):
        if obj.member_user_id is not None:
            return "ACCEPTED"
        if not obj.email:
            return None
        inv = (
            FriendInvitation.objects.filter(group_id=obj.group_id, email__iexact=obj.email.strip())
            .order_by("-created_at")
            .first()
        )
        if not inv:
            return None
        if inv.status == "PENDING" and inv.is_expired():
            return "EXPIRED"
        return inv.status

    def get_paid_total(self, obj):
        total = 0
        for expense in obj.expenses_paid.all():
            total += expense.amount
        return total

    def get_owed_total(self, obj):
        total = 0
        for share in obj.expense_shares.all():
            total += share.share_amount
        return total


class FriendExpenseShareSerializer(serializers.ModelSerializer):
    friend_name = serializers.CharField(source="friend.name", read_only=True)

    class Meta:
        model = FriendExpenseShare
        fields = ["id", "friend", "friend_name", "share_value", "share_amount"]
        read_only_fields = ["id", "friend_name", "share_amount"]


class FriendExpenseSplitInputSerializer(serializers.Serializer):
    friend = serializers.IntegerField()
    value = serializers.FloatField(required=False, default=0.0)


class FriendExpenseSerializer(serializers.ModelSerializer):
    paid_by_name = serializers.CharField(source="paid_by.name", read_only=True)
    group_name = serializers.CharField(source="group.name", read_only=True)
    group = serializers.PrimaryKeyRelatedField(
        queryset=FriendGroup.objects.all(), required=False, allow_null=True
    )
    paid_by = serializers.PrimaryKeyRelatedField(
        queryset=FriendMember.objects.all(), required=False, allow_null=True
    )
    shares = FriendExpenseShareSerializer(many=True, read_only=True)
    # Write-only helpers for computing splits
    participants = serializers.ListField(
        child=serializers.IntegerField(), write_only=True, required=False
    )
    splits = FriendExpenseSplitInputSerializer(
        many=True,
        write_only=True,
        required=False,
    )

    class Meta:
        model = FriendExpense
        fields = [
            "id",
            "group",
            "group_name",
            "paid_by",
            "paid_by_name",
            "description",
            "category",
            "amount",
            "expense_date",
            "split_type",
            "is_private",
            "notes",
            "shares",
            "participants",
            "splits",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
            "paid_by_name",
            "group_name",
            "shares",
        ]

    # ------------------------------------------------------------------
    # Split computation helpers
    # ------------------------------------------------------------------

    def _compute_shares(self, validated_data, instance=None):
        """Return list of {friend_id, share_value, share_amount} for the expense."""
        split_type = validated_data.get("split_type", instance.split_type if instance else "EQUAL")
        amount = validated_data.get("amount", instance.amount if instance else Decimal("0"))
        if amount is not None and not isinstance(amount, Decimal):
            amount = Decimal(str(amount))
        group = validated_data.get("group", instance.group if instance else None)
        participants = validated_data.pop("participants", None)
        splits = validated_data.pop("splits", None)

        active_members = list(
            FriendMember.objects.filter(group=group, is_active=True).order_by("id")
        ) if group else []

        if split_type == "EQUAL":
            if participants is None and instance:
                existing_friend_ids = list(instance.shares.values_list("friend_id", flat=True))
                if existing_friend_ids:
                    participants = existing_friend_ids

            if not participants and splits:
                participants = [int(s.get("friend")) for s in splits if s.get("friend")]

            if not participants:
                targets = active_members
            else:
                targets = [m for m in active_members if m.id in participants]
                missing = [fid for fid in participants if fid not in [m.id for m in targets]]
                if missing:
                    targets.extend(
                        FriendMember.objects.filter(id__in=missing)
                    )
            if not targets:
                return []
            count = len(targets)
            base = (amount / count).quantize(Decimal("0.01"))
            remainder = amount - base * count
            result = []
            for i, member in enumerate(targets):
                share_amount = base
                if i == 0 and remainder != 0:
                    share_amount = base + remainder
                result.append(
                    {
                        "friend_id": member.id,
                        "share_value": Decimal("1.00"),
                        "share_amount": share_amount,
                    }
                )
            return result

        if not splits:
            if instance and instance.shares.exists():
                existing_shares = instance.shares.all()
                splits = [{"friend": s.friend_id, "value": s.share_value} for s in existing_shares]
            else:
                raise serializers.ValidationError(
                    {"splits": "Splits are required for non-equal split types."}
                )

        friend_ids = [int(s.get("friend")) for s in splits]
        members = FriendMember.objects.filter(id__in=friend_ids)
        members_by_id = {m.id: m for m in members}

        result = []
        if split_type == "UNEQUAL":
            total = sum(Decimal(str(round(float(s.get("value", 0)), 2))) for s in splits)
            diff = amount - total
            if abs(diff) > Decimal("0.05"):
                raise serializers.ValidationError(
                    {"splits": "The sum of the split amounts must equal the expense amount."}
                )
            for i, s in enumerate(splits):
                fid = int(s.get("friend"))
                if fid not in members_by_id:
                    raise serializers.ValidationError(
                        {"splits": f"Friend {fid} does not belong to this group."}
                    )
                val = Decimal(str(round(float(s.get("value", 0)), 2)))
                if i == 0 and diff != 0:
                    val = val + diff
                result.append(
                    {
                        "friend_id": fid,
                        "share_value": val,
                        "share_amount": val,
                    }
                )
            return result

        if split_type == "SHARES":
            total_shares = sum(Decimal(str(round(float(s.get("value", 0)), 4))) for s in splits)
            if total_shares <= 0:
                raise serializers.ValidationError(
                    {"splits": "Total shares must be greater than zero."}
                )
            running_total = Decimal("0")
            for s in splits:
                fid = int(s.get("friend"))
                if fid not in members_by_id:
                    raise serializers.ValidationError(
                        {"splits": f"Friend {fid} does not belong to this group."}
                    )
                val = Decimal(str(round(float(s.get("value", 0)), 4)))
                share_amount = (amount * val / total_shares).quantize(
                    Decimal("0.01")
                )
                running_total += share_amount
                result.append(
                    {
                        "friend_id": fid,
                        "share_value": val,
                        "share_amount": share_amount,
                    }
                )
            if result and (amount - running_total) != 0:
                result[0]["share_amount"] += (amount - running_total)
            return result

        if split_type == "PERCENTAGE":
            total_percent = sum(Decimal(str(round(float(s.get("value", 0)), 4))) for s in splits)
            if abs(total_percent - Decimal("100")) > Decimal("0.05"):
                raise serializers.ValidationError(
                    {"splits": "Percentages must add up to 100."}
                )
            running_total = Decimal("0")
            for s in splits:
                fid = int(s.get("friend"))
                if fid not in members_by_id:
                    raise serializers.ValidationError(
                        {"splits": f"Friend {fid} does not belong to this group."}
                    )
                val = Decimal(str(round(float(s.get("value", 0)), 4)))
                share_amount = (amount * val / Decimal("100")).quantize(
                    Decimal("0.01")
                )
                running_total += share_amount
                result.append(
                    {
                        "friend_id": fid,
                        "share_value": val,
                        "share_amount": share_amount,
                    }
                )
            if result and (amount - running_total) != 0:
                result[0]["share_amount"] += (amount - running_total)
            return result

        raise serializers.ValidationError({"split_type": "Invalid split type."})


    def _save_shares(self, expense, share_data):
        expense.shares.all().delete()
        for item in share_data:
            FriendExpenseShare.objects.create(
                expense=expense,
                friend_id=item["friend_id"],
                share_value=item["share_value"],
                share_amount=item["share_amount"],
            )

    def create(self, validated_data):
        share_data = self._compute_shares(validated_data)
        expense = FriendExpense.objects.create(**validated_data)
        self._save_shares(expense, share_data)
        return expense

    def update(self, instance, validated_data):
        should_recompute = (
            "amount" in validated_data
            or "split_type" in validated_data
            or "participants" in validated_data
            or "splits" in validated_data
            or "group" in validated_data
        )
        share_data = self._compute_shares(validated_data, instance=instance) if should_recompute else None
        instance = super().update(instance, validated_data)
        if share_data is not None:
            self._save_shares(instance, share_data)
        return instance


class FriendSettlementSerializer(serializers.ModelSerializer):
    from_friend_name = serializers.CharField(source="from_friend.name", read_only=True)
    to_friend_name = serializers.CharField(source="to_friend.name", read_only=True)
    group_name = serializers.CharField(source="group.name", read_only=True)

    class Meta:
        model = FriendSettlement
        fields = [
            "id",
            "group",
            "group_name",
            "from_friend",
            "from_friend_name",
            "to_friend",
            "to_friend_name",
            "amount",
            "settlement_date",
            "payment_method",
            "notes",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "from_friend_name",
            "to_friend_name",
            "group_name",
        ]
