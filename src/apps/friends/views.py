from django.db.models import Sum
from django.db.models.functions import TruncMonth
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from apps.account.models import get_active_organization, Organization, OrganizationInvite
from apps.account.email import send_organization_invitation_email

from apps.friends.models import (
    FriendGroup,
    FriendMember,
    FriendExpense,
    FriendSettlement,
)
from apps.friends.serializers import (
    FriendGroupSerializer,
    FriendMemberSerializer,
    FriendExpenseSerializer,
    FriendSettlementSerializer,
)


def _get_user_organization(user, request=None):
    org = get_active_organization(user, request=request)
    if not org or getattr(org, "account_type", "") == "FRIEND":
        org = Organization.objects.filter(user=user, archive=False).exclude(account_type="FRIEND").first()
    if not org:
        default_name = f"{user.name or user.username}'s Organization" if (user.name or user.username) else "My Organization"
        org = Organization.objects.create(
            user=user,
            created_by=user,
            name=default_name,
            organization_name=default_name,
            email=user.email or "",
            account_type="BUSINESS",
            is_initial_default=True,
            is_default=True,
        )
        from apps.account.models import OrganizationMember
        OrganizationMember.objects.get_or_create(organization=org, user=user, defaults={"role": "OWNER"})
    return org


# ---------------------------------------------------------------------------
# Friend Groups (Zones)
# ---------------------------------------------------------------------------

class FriendGroupView(APIView):
    def get(self, request):
        org = _get_user_organization(request.user, request=request)
        qs = FriendGroup.objects.filter(organization=org) if org else FriendGroup.objects.none()
        return Response(FriendGroupSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        org = _get_user_organization(request.user, request=request)
        serializer = FriendGroupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        group = serializer.save(organization=org, created_by=request.user)

        # Send invitations and create friend members if emails are passed
        raw_invites = request.data.get("invite_emails") or request.data.get("members") or []
        if isinstance(raw_invites, str):
            raw_invites = [e.strip() for e in raw_invites.split(",") if e.strip()]

        if isinstance(raw_invites, list):
            for item in raw_invites:
                email = (item.get("email") if isinstance(item, dict) else item) or ""
                name = (item.get("name") if isinstance(item, dict) else "") or ""
                if isinstance(email, str) and email.strip():
                    email = email.strip()
                    member_name = name.strip() if name and isinstance(name, str) else email.split("@")[0]
                    # Create FriendMember
                    FriendMember.objects.get_or_create(
                        organization=org,
                        group=group,
                        email=email,
                        defaults={
                            "name": member_name,
                            "created_by": request.user,
                        },
                    )
                    # Create Organization Invite & Send Email
                    if org:
                        try:
                            invite, created = OrganizationInvite.objects.get_or_create(
                                organization=org,
                                email__iexact=email,
                                defaults={
                                    "email": email,
                                    "invited_by": request.user,
                                    "role": "MEMBER",
                                },
                            )
                            send_organization_invitation_email(invite)
                        except Exception as e:
                            print(f"Error sending friend group invitation to {email}: {e}")

        return Response(FriendGroupSerializer(group).data, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        org = _get_user_organization(request.user, request=request)
        if not org:
            return Response({"detail": "No active organization."}, status=status.HTTP_404_NOT_FOUND)
        try:
            group = FriendGroup.objects.get(id=id, organization=org)
        except FriendGroup.DoesNotExist:
            return Response({"detail": "Group not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = FriendGroupSerializer(group, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        org = _get_user_organization(request.user, request=request)
        try:
            group = FriendGroup.objects.get(id=id, organization=org)
        except FriendGroup.DoesNotExist:
            return Response({"detail": "Group not found."}, status=status.HTTP_404_NOT_FOUND)
        group.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Friend Members
# ---------------------------------------------------------------------------

class FriendMemberView(APIView):
    def get(self, request):
        org = _get_user_organization(request.user, request=request)
        qs = FriendMember.objects.filter(organization=org) if org else FriendMember.objects.none()
        group_id = request.query_params.get("group")
        if group_id:
            qs = qs.filter(group_id=group_id)
        return Response(FriendMemberSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        org = _get_user_organization(request.user, request=request)
        serializer = FriendMemberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        member = serializer.save(organization=org, created_by=request.user)

        # Auto-send invitation if member has email
        if member.email and member.email.strip() and org:
            email = member.email.strip()
            try:
                invite, created = OrganizationInvite.objects.get_or_create(
                    organization=org,
                    email__iexact=email,
                    defaults={
                        "email": email,
                        "invited_by": request.user,
                        "role": "MEMBER",
                    },
                )
                send_organization_invitation_email(invite)
            except Exception as e:
                print(f"Error sending friend invitation email to {email}: {e}")

        return Response(FriendMemberSerializer(member).data, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        org = _get_user_organization(request.user, request=request)
        if not org:
            return Response({"detail": "No active organization."}, status=status.HTTP_404_NOT_FOUND)
        try:
            member = FriendMember.objects.get(id=id, organization=org)
        except FriendMember.DoesNotExist:
            return Response({"detail": "Friend not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = FriendMemberSerializer(member, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        org = _get_user_organization(request.user, request=request)
        try:
            member = FriendMember.objects.get(id=id, organization=org)
        except FriendMember.DoesNotExist:
            return Response({"detail": "Friend not found."}, status=status.HTTP_404_NOT_FOUND)
        member.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Friend Expenses
# ---------------------------------------------------------------------------

class FriendExpenseView(APIView):
    def get(self, request):
        org = _get_user_organization(request.user, request=request)
        qs = FriendExpense.objects.filter(organization=org) if org else FriendExpense.objects.none()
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
        org = _get_user_organization(request.user, request=request)
        serializer = FriendExpenseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        expense = serializer.save(organization=org, created_by=request.user)
        return Response(FriendExpenseSerializer(expense).data, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        org = _get_user_organization(request.user, request=request)
        try:
            expense = FriendExpense.objects.get(id=id, organization=org)
        except FriendExpense.DoesNotExist:
            return Response({"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = FriendExpenseSerializer(expense, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(FriendExpenseSerializer(expense).data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        org = _get_user_organization(request.user, request=request)
        try:
            expense = FriendExpense.objects.get(id=id, organization=org)
        except FriendExpense.DoesNotExist:
            return Response({"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND)
        expense.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Settlements
# ---------------------------------------------------------------------------

class FriendSettlementView(APIView):
    def get(self, request):
        org = _get_user_organization(request.user, request=request)
        qs = FriendSettlement.objects.filter(organization=org) if org else FriendSettlement.objects.none()
        group_id = request.query_params.get("group")
        if group_id:
            qs = qs.filter(group_id=group_id)
        return Response(FriendSettlementSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        org = _get_user_organization(request.user, request=request)
        serializer = FriendSettlementSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        settlement = serializer.save(organization=org, created_by=request.user)
        return Response(FriendSettlementSerializer(settlement).data, status=status.HTTP_201_CREATED)

    def delete(self, request, id):
        org = _get_user_organization(request.user, request=request)
        try:
            settlement = FriendSettlement.objects.get(id=id, organization=org)
        except FriendSettlement.DoesNotExist:
            return Response({"detail": "Settlement not found."}, status=status.HTTP_404_NOT_FOUND)
        settlement.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Friend Zone Dashboard Summary
# ---------------------------------------------------------------------------

class FriendZoneSummaryView(APIView):
    def get(self, request):
        org = _get_user_organization(request.user, request=request)
        if not org:
            return Response({"detail": "No active organization."}, status=status.HTTP_404_NOT_FOUND)

        group_id = request.query_params.get("group")
        groups = FriendGroup.objects.filter(organization=org)
        active_group = None
        if group_id:
            active_group = groups.filter(id=group_id).first()
        elif groups.exists():
            active_group = groups.first()

        member_qs = FriendMember.objects.filter(organization=org, is_active=True)
        expense_qs = FriendExpense.objects.filter(organization=org, is_private=False)
        settlement_qs = FriendSettlement.objects.filter(organization=org)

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
                    organization=org, shares__friend=friend, is_private=False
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
                    "month": item["month"].strftime("%Y-%m") if item["month"] else None,
                    "total": item["total"],
                }
                for item in monthly_expense
            ],
        }
        return Response(data, status=status.HTTP_200_OK)
