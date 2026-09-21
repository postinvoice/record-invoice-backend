from django.conf import settings
from django.core.mail import send_mail
from django.db.models import Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone
from django.utils.html import escape
import urllib.parse
import uuid
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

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


def send_friend_invitation_email(email, group_name, inviter_name, group_id):
    """Send a simple invitation email for friend groups (no organization required)."""
    frontend_url = getattr(settings, "FRONTEND_URL", "http://localhost:9200").rstrip("/")

    token = uuid.uuid4().hex[:32]
    params = urllib.parse.urlencode({
        "token": token,
        "group_id": group_id,
        "group_name": group_name,
        "email": email,
    })
    accept_link = f"{frontend_url}/#/friends/accept-invite?{params}"

    subject = f"Invitation to join {group_name} on Record Invoice"
    message = (
        f"Hello,\n\n"
        f"{inviter_name} has invited you to join the friend group \"{group_name}\" on Record Invoice.\n\n"
        f"Click the link below to accept the invitation and access the group:\n"
        f"{accept_link}\n\n"
        f"Your invitation token: {token}\n"
        f"This invitation will expire in 7 days.\n\n"
        f"If you did not expect this invitation, you can safely ignore this email.\n\n"
        f"Kind regards,\n"
        f"Record Invoice\n"
    )

    html_message = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 24px; border: 1px solid #e5e7eb; border-radius: 8px; background-color: #ffffff;">
        <h2 style="color: #111827; margin-top: 0;">Record Invoice</h2>
        <p style="color: #4b5563; font-size: 15px;">Hello,</p>
        <p style="color: #4b5563; font-size: 15px;">
            <strong>{escape(inviter_name)}</strong> has invited you to join <strong>{escape(group_name)}</strong> on Record Invoice.
        </p>
        <div style="background-color: #f3f4f6; padding: 16px 20px; border-radius: 6px; margin: 20px 0;">
            <p style="margin: 0 0 8px 0; font-size: 14px; color: #374151;"><strong>Group:</strong> {escape(group_name)}</p>
            <p style="margin: 0; font-size: 13px; color: #6b7280;">Expires in 7 days</p>
        </div>
        <p style="margin: 24px 0;">
            <a href="{accept_link}" style="display: inline-block; padding: 12px 24px; background-color: #2563eb; color: #ffffff; text-decoration: none; border-radius: 6px; font-weight: 600; font-size: 15px;">Accept Invitation</a>
        </p>
        <p style="color: #6b7280; font-size: 13px;">Or copy and paste this token into your dashboard: <code style="background: #e5e7eb; padding: 2px 6px; border-radius: 4px; font-weight: bold;">{escape(token)}</code></p>
        <p style="color: #6b7280; font-size: 13px; margin-top: 24px;">If you did not expect this invitation, you can safely ignore this email.</p>
        <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 20px 0;" />
        <p style="color: #9ca3af; font-size: 12px; margin-bottom: 0;">Kind regards,<br>Record Invoice Team</p>
    </div>
    """

    try:
        sender = getattr(settings, "EMAIL_HOST_USER", None) or "onboarding@resend.dev"
        send_mail(subject, message, sender, [email], html_message=html_message)
        return True, None
    except Exception as e:
        error_msg = str(e)
        if "API key is invalid" in error_msg or "401" in error_msg:
            error_msg = "Email service configuration error (Invalid API Key). Please contact the administrator."
        return False, error_msg


# ---------------------------------------------------------------------------
# Friend Groups (Zones)
# ---------------------------------------------------------------------------

class FriendGroupView(APIView):
    def get(self, request):
        qs = FriendGroup.objects.filter(user=request.user)
        return Response(FriendGroupSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = FriendGroupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        group = serializer.save(user=request.user, created_by=request.user)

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
                        user=request.user,
                        group=group,
                        email=email,
                        defaults={
                            "name": member_name,
                            "created_by": request.user,
                        },
                    )
                    # Send friend group invitation email
                    try:
                        inviter_name = request.user.name or request.user.username or "A friend"
                        send_friend_invitation_email(email, group.name, inviter_name, group.id)
                    except Exception as e:
                        print(f"Error sending friend group invitation to {email}: {e}")

        return Response(FriendGroupSerializer(group).data, status=status.HTTP_201_CREATED)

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

class FriendMemberView(APIView):
    def get(self, request):
        qs = FriendMember.objects.filter(user=request.user)
        group_id = request.query_params.get("group")
        if group_id:
            qs = qs.filter(group_id=group_id)
        return Response(FriendMemberSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = FriendMemberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        member = serializer.save(user=request.user, created_by=request.user)

        # Auto-send invitation if member has email
        if member.email and member.email.strip():
            email = member.email.strip()
            try:
                inviter_name = request.user.name or request.user.username or "A friend"
                group_name = member.group.name if member.group else "friend group"
                send_friend_invitation_email(email, group_name, inviter_name, member.group_id)
            except Exception as e:
                print(f"Error sending friend invitation email to {email}: {e}")

        return Response(FriendMemberSerializer(member).data, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        try:
            member = FriendMember.objects.get(id=id, user=request.user)
        except FriendMember.DoesNotExist:
            return Response({"detail": "Friend not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = FriendMemberSerializer(member, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        try:
            member = FriendMember.objects.get(id=id, user=request.user)
        except FriendMember.DoesNotExist:
            return Response({"detail": "Friend not found."}, status=status.HTTP_404_NOT_FOUND)
        member.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Friend Expenses
# ---------------------------------------------------------------------------

class FriendExpenseView(APIView):
    def get(self, request):
        qs = FriendExpense.objects.filter(user=request.user)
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
        from django.db import transaction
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
            expense = FriendExpense.objects.get(id=id, user=request.user)
        except FriendExpense.DoesNotExist:
            return Response({"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = FriendExpenseSerializer(expense, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(FriendExpenseSerializer(expense).data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        try:
            expense = FriendExpense.objects.get(id=id, user=request.user)
        except FriendExpense.DoesNotExist:
            return Response({"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND)
        expense.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Settlements
# ---------------------------------------------------------------------------

class FriendSettlementView(APIView):
    def get(self, request):
        qs = FriendSettlement.objects.filter(user=request.user)
        group_id = request.query_params.get("group")
        if group_id:
            qs = qs.filter(group_id=group_id)
        return Response(FriendSettlementSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = FriendSettlementSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        settlement = serializer.save(user=request.user, created_by=request.user)
        return Response(FriendSettlementSerializer(settlement).data, status=status.HTTP_201_CREATED)

    def delete(self, request, id):
        try:
            settlement = FriendSettlement.objects.get(id=id, user=request.user)
        except FriendSettlement.DoesNotExist:
            return Response({"detail": "Settlement not found."}, status=status.HTTP_404_NOT_FOUND)
        settlement.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Friend Zone Dashboard Summary
# ---------------------------------------------------------------------------

class FriendZoneSummaryView(APIView):
    def get(self, request):
        group_id = request.query_params.get("group")
        groups = FriendGroup.objects.filter(user=request.user)
        active_group = None
        if group_id:
            active_group = groups.filter(id=group_id).first()
        elif groups.exists():
            active_group = groups.first()

        member_qs = FriendMember.objects.filter(user=request.user, is_active=True)
        expense_qs = FriendExpense.objects.filter(user=request.user, is_private=False)
        settlement_qs = FriendSettlement.objects.filter(user=request.user)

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
                    user=request.user, shares__friend=friend, is_private=False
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
