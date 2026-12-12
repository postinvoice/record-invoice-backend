from django.db import transaction
from django.db.models import Sum, Q
from django.db.models.functions import TruncMonth
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.throttling import UserRateThrottle

from apps.friends.invitations import (
    MAX_INVITES_PER_REQUEST,
    invite_email_to_group,
    normalize_email,
    parse_email_list,
    send_friend_invitation_email,  # noqa: F401  (re-exported for backwards compatibility)
)

from apps.friends.models import (
    FriendGroup,
    FriendMember,
    FriendInvitation,
    FriendExpense,
    FriendSettlement,
)
from apps.friends.serializers import (
    FriendGroupSerializer,
    FriendMemberSerializer,
    FriendExpenseSerializer,
    FriendSettlementSerializer,
)


class FriendInviteRateThrottle(UserRateThrottle):
    """Limit how many invitation emails a single user can trigger."""

    scope = "friend_invite"
    rate = "60/hour"


class FriendsAPIView(APIView):
    """Base view: every friends endpoint requires an authenticated user."""

    permission_classes = [IsAuthenticated]


def get_or_create_default_group(user):
    group = get_user_groups(user).first()
    if group:
        return group
    return FriendGroup.objects.create(
        user=user,
        created_by=user,
        name=f"{user.name or user.username or 'My'}'s Circle",
        description="Default friend circle",
    )


def ensure_group_owner_is_member(group):
    """Ensure the group creator/owner has an active FriendMember record in the group."""
    if not group or not group.user:
        return None
    owner = group.user
    # 1. Check if member_user already linked
    member = FriendMember.objects.filter(group=group, member_user=owner).first()
    if member:
        if not member.is_active:
            member.is_active = True
            member.save(update_fields=["is_active", "updated_at"])
        return member

    # 2. Check if unlinked member exists with owner's email
    if owner.email:
        member = FriendMember.objects.filter(group=group, email__iexact=owner.email.strip()).first()
        if member:
            member.member_user = owner
            member.is_active = True
            if not member.name or member.name == "You" or member.name == "Member":
                member.name = owner.name or getattr(owner, "first_name", "") or owner.username or "You"
            member.save()
            return member

    # 3. Create member record for owner
    return FriendMember.objects.create(
        group=group,
        user=owner,
        member_user=owner,
        created_by=owner,
        name=owner.name or getattr(owner, "first_name", "") or owner.username or "You",
        email=owner.email,
        is_active=True,
    )


def get_user_groups(request_user):
    """Get all groups where user is owner or member."""
    member_groups = FriendGroup.objects.filter(members__member_user=request_user, members__is_active=True)
    owned_groups = FriendGroup.objects.filter(user=request_user)
    return (member_groups | owned_groups).distinct()


def get_user_group_ids(request_user):
    """Get all group IDs where user is owner or member."""
    return get_user_groups(request_user).values_list("id", flat=True)


# ---------------------------------------------------------------------------
# Friend Invitations
# ---------------------------------------------------------------------------


class FriendInvitationView(FriendsAPIView):
    """Handle friend group invitations."""

    def get_throttles(self):
        if self.request.method == "POST":
            return [FriendInviteRateThrottle()]
        return super().get_throttles()

    def get(self, request):
        """List pending invitations.

        * With ``?group=<id>``: list pending invitations sent for that group
          (only if the caller belongs to the group; tokens are omitted).
        * Without ``?group``: list pending invitations received by the current
          user (matched by email or linked account).
        """
        group_id = request.query_params.get("group")
        if group_id:
            group = get_user_groups(request.user).filter(id=group_id).first()
            if not group:
                return Response({"error": "Group not found."}, status=status.HTTP_404_NOT_FOUND)
            invitations = FriendInvitation.objects.filter(
                group=group,
                status="PENDING",
                expires_at__gt=timezone.now(),
            ).select_related("group", "invited_by")
            data = [{
                "id": inv.id,
                "group_id": inv.group.id,
                "group_name": inv.group.name,
                "invited_by": inv.invited_by.name or inv.invited_by.username,
                "invited_by_id": inv.invited_by.id,
                "email": inv.email,
                "has_account": inv.invited_user_id is not None,
                "status": inv.status,
                "message": inv.message,
                "created_at": inv.created_at,
                "expires_at": inv.expires_at,
            } for inv in invitations]
            return Response(data, status=status.HTTP_200_OK)

        user_email = request.user.email.strip().lower() if request.user.email else ""
        lookup = Q(invited_user=request.user)
        if user_email:
            lookup |= Q(email__iexact=user_email)
        invitations = FriendInvitation.objects.filter(
            lookup,
            status="PENDING",
            expires_at__gt=timezone.now(),
        ).select_related("group", "invited_by")
        data = [{
            "id": inv.id,
            "group_id": inv.group.id,
            "group_name": inv.group.name,
            "invited_by": inv.invited_by.name or inv.invited_by.username,
            "invited_by_id": inv.invited_by.id,
            "email": inv.email,
            "token": inv.token,
            "message": inv.message,
            "created_at": inv.created_at,
            "expires_at": inv.expires_at,
        } for inv in invitations]
        return Response(data, status=status.HTTP_200_OK)

    def post(self, request):
        """Invite people to a friend group by email.

        Works for people with or without an account. People without an account
        receive an email asking them to sign up with that address; the pending
        invitation is attached to their account once they register.

        Body: ``{"group": <id>, "emails": ["a@x.com", ...] | "a@x.com,b@y.com",
        "message": "optional note", "resend": false}``
        """
        group_id = request.data.get("group_id") or request.data.get("group")
        raw_emails = request.data.get("emails") or request.data.get("email") or []
        message = request.data.get("message") or ""
        if not isinstance(message, str):
            message = ""
        resend = str(request.data.get("resend", "")).lower() in ("1", "true", "yes")

        emails, invalid = parse_email_list(raw_emails)
        if not emails and not invalid:
            return Response({"error": "At least one email is required."}, status=status.HTTP_400_BAD_REQUEST)
        if len(emails) > MAX_INVITES_PER_REQUEST:
            return Response(
                {"error": f"You can invite at most {MAX_INVITES_PER_REQUEST} people at a time."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if group_id:
            group = get_user_groups(request.user).filter(id=group_id).first()
            if not group:
                return Response({"error": "Group not found."}, status=status.HTTP_404_NOT_FOUND)
        else:
            group = get_or_create_default_group(request.user)
        ensure_group_owner_is_member(group)

        results = [
            {"email": value, "status": "invalid", "detail": "Invalid email address."}
            for value in invalid
        ]
        for email in emails:
            results.append(
                invite_email_to_group(group, email, request.user, message=message, resend=resend)
            )

        sent = [r for r in results if r["status"] == "sent"]
        return Response(
            {
                "group": FriendGroupSerializer(group).data,
                "invitations": results,
                "sent_count": len(sent),
            },
            status=status.HTTP_201_CREATED if sent else status.HTTP_200_OK,
        )


class FriendInvitationAcceptView(FriendsAPIView):
    """Accept a friend group invitation."""
    
    def post(self, request):
        token = (request.data.get("token") or "").strip()
        if not token:
            return Response({"error": "token is required"}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            invitation = (
                FriendInvitation.objects.select_for_update()
                .select_related("group", "group__user", "invited_by")
                .filter(token=token, status="PENDING")
                .first()
            )
            if not invitation:
                return Response({"error": "Invalid or expired invitation"}, status=status.HTTP_404_NOT_FOUND)

            if invitation.is_expired():
                invitation.status = "EXPIRED"
                invitation.save(update_fields=["status"])
                return Response({"error": "Invitation has expired"}, status=status.HTTP_400_BAD_REQUEST)

            # Verify the invitation belongs to the authenticated user.
            user_email = (request.user.email or "").strip().lower()
            if invitation.invited_user_id and invitation.invited_user_id != request.user.id:
                return Response(
                    {"error": "This invitation was sent to another account."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if user_email and invitation.email.strip().lower() != user_email:
                return Response(
                    {"error": "Please log in with the invited email address to accept this invitation."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            if invitation.group.user_id == request.user.id:
                return Response({"error": "You already own this group."}, status=status.HTTP_400_BAD_REQUEST)

            # Accept invitation
            invitation.status = "ACCEPTED"
            invitation.invited_user = request.user
            invitation.accepted_at = timezone.now()
            invitation.save(update_fields=["status", "invited_user", "accepted_at"])

            # Ensure group creator/owner has an active member record
            ensure_group_owner_is_member(invitation.group)

            # Create or update FriendMember for the accepting user
            canonical_email = invitation.email.strip().lower()
            member = FriendMember.objects.filter(
                group=invitation.group, member_user=request.user
            ).first()
            if not member:
                member = FriendMember.objects.filter(
                    group=invitation.group, email__iexact=canonical_email
                ).first()

            user_display_name = (
                request.user.name
                or getattr(request.user, "first_name", "")
                or request.user.username
                or canonical_email.split("@")[0]
            )

            if member:
                member.is_active = True
                member.member_user = request.user
                member.email = canonical_email
                if not member.name or member.name in ("Member", "You", canonical_email.split("@")[0]):
                    member.name = user_display_name
                member.save()
            else:
                member = FriendMember.objects.create(
                    group=invitation.group,
                    user=invitation.group.user,
                    member_user=request.user,
                    created_by=invitation.invited_by,
                    name=user_display_name,
                    email=canonical_email,
                    is_active=True,
                )

        return Response({
            "success": True,
            "group": FriendGroupSerializer(invitation.group).data,
            "member": FriendMemberSerializer(member).data,
        }, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Friend Groups (Zones)
# ---------------------------------------------------------------------------


class FriendGroupView(FriendsAPIView):
    def get(self, request):
        """Get all groups where user is owner or member."""
        groups = get_user_groups(request.user)
        for g in groups:
            ensure_group_owner_is_member(g)
        return Response(FriendGroupSerializer(groups, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = FriendGroupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        group = serializer.save(user=request.user, created_by=request.user)

        # Add creator as member
        ensure_group_owner_is_member(group)

        # Send invitations if emails are passed
        raw_invites = request.data.get("invite_emails") or request.data.get("members") or []
        if isinstance(raw_invites, str):
            raw_invites = [e.strip() for e in raw_invites.split(",") if e.strip()]

        emails, invalid = parse_email_list(raw_invites)
        results = [
            {"email": value, "status": "invalid", "detail": "Invalid email address."}
            for value in invalid
        ]
        for email in emails[:MAX_INVITES_PER_REQUEST]:
            results.append(invite_email_to_group(group, email, request.user))

        data = dict(FriendGroupSerializer(group).data)
        if results:
            data["invitations"] = results
        return Response(data, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        try:
            group = FriendGroup.objects.get(id=id, user=request.user)
        except FriendGroup.DoesNotExist:
            return Response({"detail": "Group not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = FriendGroupSerializer(group, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        try:
            group = FriendGroup.objects.get(id=id, user=request.user)
        except FriendGroup.DoesNotExist:
            return Response({"detail": "Group not found."}, status=status.HTTP_404_NOT_FOUND)
        group.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Friend Members
# ---------------------------------------------------------------------------


class FriendMemberView(FriendsAPIView):
    def get(self, request):
        """Get members of groups where user is owner or member."""
        group_ids = get_user_group_ids(request.user)
        for group in FriendGroup.objects.filter(id__in=group_ids):
            ensure_group_owner_is_member(group)
        qs = FriendMember.objects.filter(group_id__in=group_ids, is_active=True)
        group_id = request.query_params.get("group")
        if group_id:
            qs = qs.filter(group_id=group_id)
        return Response(FriendMemberSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def get_throttles(self):
        if self.request.method == "POST":
            return [FriendInviteRateThrottle()]
        return super().get_throttles()

    def post(self, request):
        """Add a friend to a group and, if an email is given, invite them.

        The friend does not need an account: a placeholder member is created
        (so expenses can be split with them immediately) and an invitation
        email is sent. When they sign up / log in and accept, the placeholder
        is linked to their account.
        """
        group_id = request.data.get("group")
        if group_id:
            group = get_user_groups(request.user).filter(id=group_id).first()
            if not group:
                return Response({"detail": "Group not found."}, status=status.HTTP_404_NOT_FOUND)
        else:
            group = get_or_create_default_group(request.user)
        ensure_group_owner_is_member(group)

        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        data["group"] = group.id
        # Linking to an account only happens through invitation acceptance.
        data.pop("member_user", None)
        data.pop("user", None)

        raw_email = data.get("email")
        email = None
        if isinstance(raw_email, str) and raw_email.strip():
            email = normalize_email(raw_email)
            if not email:
                return Response({"email": ["Enter a valid email address."]}, status=status.HTTP_400_BAD_REQUEST)
            data["email"] = email
            if request.user.email and request.user.email.strip().lower() == email:
                return Response({"email": ["You cannot invite yourself."]}, status=status.HTTP_400_BAD_REQUEST)
            if FriendMember.objects.filter(group=group, is_active=True).filter(
                Q(email__iexact=email) | Q(member_user__email__iexact=email)
            ).exists():
                return Response(
                    {"email": ["This person is already a member of this group."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        if not (data.get("name") or "").strip() and email:
            data["name"] = email.split("@")[0]

        serializer = FriendMemberSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            member = serializer.save(user=request.user, created_by=request.user)

        invitation_result = None
        if email:
            invitation_result = invite_email_to_group(group, email, request.user)

        response_data = dict(FriendMemberSerializer(member).data)
        if invitation_result is not None:
            response_data["invitation"] = invitation_result
        return Response(response_data, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        """Update member (only owner can update)."""
        try:
            group_ids = get_user_group_ids(request.user)
            member = FriendMember.objects.get(id=id, group_id__in=group_ids)
        except FriendMember.DoesNotExist:
            return Response({"detail": "Friend not found."}, status=status.HTTP_404_NOT_FOUND)
        
        # Only group owner can update member details
        if member.group.user != request.user:
            return Response({"detail": "Only group owner can update members."}, status=status.HTTP_403_FORBIDDEN)
        
        serializer = FriendMemberSerializer(member, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        """Delete member or leave group."""
        try:
            group_ids = get_user_group_ids(request.user)
            member = FriendMember.objects.get(id=id, group_id__in=group_ids)
        except FriendMember.DoesNotExist:
            return Response({"detail": "Friend not found."}, status=status.HTTP_404_NOT_FOUND)
        
        # If member is the requesting user (member_user), they are leaving the group
        if member.member_user == request.user:
            member.is_active = False
            member.save()
            return Response({"detail": "You have left the group."}, status=status.HTTP_200_OK)
        
        # If group owner, they can remove other members
        if member.group.user == request.user:
            member.is_active = False
            member.save()
            return Response({"detail": "Member removed from group."}, status=status.HTTP_200_OK)
        
        return Response({"detail": "Not authorized to remove this member."}, status=status.HTTP_403_FORBIDDEN)


# ---------------------------------------------------------------------------
# Friend Expenses
# ---------------------------------------------------------------------------


class FriendExpenseView(FriendsAPIView):
    def get(self, request):
        """Get expenses for groups where user is owner or member."""
        group_ids = get_user_group_ids(request.user)
        qs = FriendExpense.objects.filter(group_id__in=group_ids, is_private=False)
        group_id = request.query_params.get("group")
        if group_id:
            qs = qs.filter(group_id=group_id)
        category = request.query_params.get("category")
        if category:
            qs = qs.filter(category__iexact=category)
        start = request.query_params.get("start")
        end = request.query_params.get("end")
        if start:
            qs = qs.filter(expense_date__gte=start)
        if end:
            qs = qs.filter(expense_date__lte=end)
        return Response(FriendExpenseSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        is_many = isinstance(request.data, list)
        items_data = request.data if is_many else [request.data]

        created_expenses = []
        with transaction.atomic():
            for item in items_data:
                serializer = FriendExpenseSerializer(data=item)
                serializer.is_valid(raise_exception=True)
                expense = serializer.save(user=request.user, created_by=request.user)
                created_expenses.append(FriendExpenseSerializer(expense).data)

        if is_many:
            return Response(created_expenses, status=status.HTTP_201_CREATED)
        return Response(created_expenses[0] if created_expenses else {}, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        try:
            group_ids = get_user_group_ids(request.user)
            expense = FriendExpense.objects.get(id=id, group_id__in=group_ids)
        except FriendExpense.DoesNotExist:
            return Response({"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = FriendExpenseSerializer(expense, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(FriendExpenseSerializer(expense).data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        try:
            group_ids = get_user_group_ids(request.user)
            expense = FriendExpense.objects.get(id=id, group_id__in=group_ids)
        except FriendExpense.DoesNotExist:
            return Response({"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND)
        expense.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Settlements
# ---------------------------------------------------------------------------


class FriendSettlementView(FriendsAPIView):
    def get(self, request):
        group_ids = get_user_group_ids(request.user)
        qs = FriendSettlement.objects.filter(group_id__in=group_ids)
        group_id = request.query_params.get("group")
        if group_id:
            qs = qs.filter(group_id=group_id)
        return Response(FriendSettlementSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        group_ids = get_user_group_ids(request.user)
        group_id = request.data.get("group")
        if not group_id or int(group_id) not in group_ids:
            return Response({"error": "Group not found or no permission"}, status=status.HTTP_403_FORBIDDEN)
        
        serializer = FriendSettlementSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        settlement = serializer.save(user=request.user, created_by=request.user)
        return Response(FriendSettlementSerializer(settlement).data, status=status.HTTP_201_CREATED)

    def delete(self, request, id):
        try:
            group_ids = get_user_group_ids(request.user)
            settlement = FriendSettlement.objects.get(id=id, group_id__in=group_ids)
        except FriendSettlement.DoesNotExist:
            return Response({"detail": "Settlement not found."}, status=status.HTTP_404_NOT_FOUND)
        settlement.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Friend Zone Dashboard Summary
# ---------------------------------------------------------------------------


class FriendZoneSummaryView(FriendsAPIView):
    def get(self, request):
        group_id = request.query_params.get("group")
        groups = get_user_groups(request.user)
        for g in groups:
            ensure_group_owner_is_member(g)
        active_group = None
        if group_id:
            active_group = groups.filter(id=group_id).first()
        elif groups.exists():
            active_group = groups.first()

        member_qs = FriendMember.objects.filter(
            group_id__in=get_user_group_ids(request.user),
            is_active=True
        )
        expense_qs = FriendExpense.objects.filter(
            group_id__in=get_user_group_ids(request.user),
            is_private=False
        )
        settlement_qs = FriendSettlement.objects.filter(
            group_id__in=get_user_group_ids(request.user)
        )

        if active_group:
            member_qs = member_qs.filter(group=active_group)
            expense_qs = expense_qs.filter(group=active_group)
            settlement_qs = settlement_qs.filter(group=active_group)

        expense_total = expense_qs.aggregate(total=Sum("amount"))["total"] or 0
        member_count = member_qs.count()
        settlement_total = settlement_qs.aggregate(total=Sum("amount"))["total"] or 0

        # Per-friend balances
        friend_balances = []
        for friend in member_qs:
            paid = (
                expense_qs.filter(paid_by=friend).aggregate(total=Sum("amount"))["total"] or 0
            )
            owed = (
                FriendExpense.objects.filter(
                    group_id__in=get_user_group_ids(request.user),
                    shares__friend=friend, is_private=False
                )
                .aggregate(total=Sum("shares__share_amount"))["total"]
                or 0
            )
            settled_out = (
                settlement_qs.filter(from_friend=friend).aggregate(total=Sum("amount"))["total"]
                or 0
            )
            settled_in = (
                settlement_qs.filter(to_friend=friend).aggregate(total=Sum("amount"))["total"]
                or 0
            )
            net = paid - owed - settled_out + settled_in
            friend_balances.append(
                {
                    "friend_id": friend.id,
                    "friend_name": friend.name,
                    "group_id": friend.group_id,
                    "group_name": friend.group.name,
                    "paid_total": paid,
                    "owed_total": owed,
                    "settled_out": settled_out,
                    "settled_in": settled_in,
                    "net_balance": net,
                    "expense_count": expense_qs.filter(paid_by=friend).count(),
                }
            )

        # Simplified who-owes-whom: creditors vs debtors greedy matching
        creditors = sorted(
            [f for f in friend_balances if f["net_balance"] > 0],
            key=lambda f: f["net_balance"],
            reverse=True,
        )
        debtors = sorted(
            [f for f in friend_balances if f["net_balance"] < 0],
            key=lambda f: f["net_balance"],
        )
        suggestions = []
        ci, di = 0, 0
        while ci < len(creditors) and di < len(debtors):
            credit = creditors[ci]["net_balance"]
            debt = -debtors[di]["net_balance"]
            settle = min(credit, debt)
            suggestions.append(
                {
                    "from_friend_id": debtors[di]["friend_id"],
                    "from_friend_name": debtors[di]["friend_name"],
                    "to_friend_id": creditors[ci]["friend_id"],
                    "to_friend_name": creditors[ci]["friend_name"],
                    "amount": settle,
                }
            )
            creditors[ci]["net_balance"] -= settle
            debtors[di]["net_balance"] += settle
            if creditors[ci]["net_balance"] <= 0:
                ci += 1
            if debtors[di]["net_balance"] >= 0:
                di += 1

        # Category breakdown
        expense_by_category = [
            {"category": item["category"] or "Uncategorized", "total": item["total"]}
            for item in (
                expense_qs.values("category")
                .annotate(total=Sum("amount"))
                .order_by("-total")
            )
            if item["total"]
        ]

        # Monthly spending trend
        monthly_expense = (
            expense_qs.annotate(month=TruncMonth("expense_date"))
            .values("month")
            .annotate(total=Sum("amount"))
            .order_by("-month")[:6]
        )

        data = {
            "group_count": groups.count(),
            "active_group": FriendGroupSerializer(active_group).data if active_group else None,
            "member_count": member_count,
            "expense_total": expense_total,
            "settlement_total": settlement_total,
            "friend_balances": friend_balances,
            "settle_suggestions": suggestions,
            "expense_by_category": expense_by_category,
            "recent_expenses": FriendExpenseSerializer(expense_qs[:5], many=True).data,
            "recent_settlements": FriendSettlementSerializer(settlement_qs[:5], many=True).data,
            "monthly_expense": [
                {
                    "month": item["month"].strftime("%Y-%m"),
                    "total": item["total"],
                }
                for item in monthly_expense
                if item["month"] and item["total"]
            ],
        }
        return Response(data, status=status.HTTP_200_OK)