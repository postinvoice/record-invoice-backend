from django.conf import settings
from django.core.mail import send_mail
from django.db.models import Sum, Q
from django.db.models.functions import TruncMonth
from django.utils import timezone
from django.utils.html import escape
from datetime import timedelta
import urllib.parse
import uuid
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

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


def send_friend_invitation_email(email, group_name, inviter_name, group_id, token):
    """Send a simple invitation email for friend groups (no organization required)."""
    frontend_url = getattr(settings, "FRONTEND_URL", "http://localhost:9200").rstrip("/")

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


class FriendInvitationView(APIView):
    """Handle friend group invitations."""
    
    def get(self, request):
        """List pending invitations for the current user (by email or linked account)."""
        user_email = request.user.email.lower() if request.user.email else ""
        invitations = FriendInvitation.objects.filter(
            Q(email__iexact=user_email) | Q(invited_user=request.user),
            status="PENDING",
            expires_at__gt=timezone.now()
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
        """Send invitation(s) to join a friend group."""
        group_id = request.data.get("group_id") or request.data.get("group")
        emails = request.data.get("emails") or request.data.get("email") or []
        message = request.data.get("message", "")
        
        group = None
        if group_id:
            group = get_user_groups(request.user).filter(id=group_id).first()
        if not group:
            group = get_user_groups(request.user).first()
            if not group:
                group_name = f"{request.user.name or request.user.username or 'My'}'s Circle"
                group = FriendGroup.objects.create(
                    user=request.user,
                    created_by=request.user,
                    name=group_name,
                    description="Default friend circle",
                )
        if group:
            ensure_group_owner_is_member(group)
        
        if isinstance(emails, str):
            emails = [e.strip() for e in emails.split(",") if e.strip()]
        
        if not isinstance(emails, list) or not emails:
            return Response({"error": "emails list is required"}, status=status.HTTP_400_BAD_REQUEST)
        
        inviter_name = request.user.name or request.user.username or "A friend"
        results = []
        
        for email in emails:
            # Check if already a member
            existing_member = FriendMember.objects.filter(
                group=group, member_user__email=email, is_active=True
            ).first()
            if existing_member:
                results.append({"email": email, "status": "already_member", "detail": "User is already a member"})
                continue
            
            # Check for existing pending invitation
            existing_inv = FriendInvitation.objects.filter(
                group=group, email=email, status="PENDING"
            ).filter(expires_at__gt=timezone.now()).first()
            if existing_inv:
                results.append({"email": email, "status": "pending", "detail": "Invitation already sent"})
                continue
            
            # Create invitation
            expires_at = timezone.now() + timedelta(days=7)
            invitation = FriendInvitation.objects.create(
                group=group,
                email=email,
                invited_by=request.user,
                message=message,
                expires_at=expires_at,
            )
            
            # Send email
            success, error = send_friend_invitation_email(
                email, group.name, inviter_name, group.id, invitation.token
            )
            
            if success:
                results.append({"email": email, "status": "sent", "invitation_id": invitation.id})
            else:
                results.append({"email": email, "status": "failed", "error": error})
        
        return Response({"invitations": results}, status=status.HTTP_201_CREATED)


class FriendInvitationAcceptView(APIView):
    """Accept a friend group invitation."""
    
    def post(self, request):
        token = request.data.get("token")
        email = request.data.get("email") or (request.user.email if request.user.is_authenticated else None)
        
        if not token:
            return Response({"error": "token is required"}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            if email:
                invitation = FriendInvitation.objects.get(
                    token=token, email__iexact=email.strip(), status="PENDING"
                )
            else:
                invitation = FriendInvitation.objects.get(
                    token=token, status="PENDING"
                )
        except FriendInvitation.DoesNotExist:
            return Response({"error": "Invalid or expired invitation"}, status=status.HTTP_404_NOT_FOUND)
        
        if invitation.is_expired():
            invitation.status = "EXPIRED"
            invitation.save()
            return Response({"error": "Invitation has expired"}, status=status.HTTP_400_BAD_REQUEST)
        
        # Accept invitation
        invitation.status = "ACCEPTED"
        invitation.invited_user = request.user
        invitation.accepted_at = timezone.now()
        invitation.save()
        
        # Ensure group creator/owner has an active member record
        ensure_group_owner_is_member(invitation.group)

        # Create or update FriendMember for the accepting user
        member = FriendMember.objects.filter(
            group=invitation.group, member_user=request.user
        ).first()
        if not member and email:
            member = FriendMember.objects.filter(
                group=invitation.group, email__iexact=email.strip()
            ).first()

        user_display_name = request.user.name or getattr(request.user, "first_name", "") or request.user.username or (email.split("@")[0] if email else "Member")

        if member:
            member.is_active = True
            member.member_user = request.user
            if email:
                member.email = email
            if not member.name or member.name == "Member" or member.name == "You":
                member.name = user_display_name
            member.save()
        else:
            member = FriendMember.objects.create(
                group=invitation.group,
                user=invitation.group.user,
                member_user=request.user,
                created_by=invitation.invited_by,
                name=user_display_name,
                email=email or request.user.email,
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


class FriendGroupView(APIView):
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

        if isinstance(raw_invites, list) and raw_invites:
            emails = []
            for item in raw_invites:
                email = (item.get("email") if isinstance(item, dict) else item) or ""
                if isinstance(email, str) and email.strip():
                    emails.append(email.strip())
            
            if emails:
                # Use the invitation endpoint logic
                inviter_name = request.user.name or request.user.username or "A friend"
                for email in emails:
                    existing_member = FriendMember.objects.filter(
                        group=group, member_user__email=email, is_active=True
                    ).first()
                    if existing_member:
                        continue
                    
                    existing_inv = FriendInvitation.objects.filter(
                        group=group, email=email, status="PENDING"
                    ).filter(expires_at__gt=timezone.now()).first()
                    if existing_inv:
                        continue
                    
                    expires_at = timezone.now() + timedelta(days=7)
                    invitation = FriendInvitation.objects.create(
                        group=group,
                        email=email,
                        invited_by=request.user,
                        expires_at=expires_at,
                    )
                    try:
                        send_friend_invitation_email(
                            email, group.name, inviter_name, group.id, invitation.token
                        )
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
        """Get members of groups where user is owner or member."""
        group_ids = get_user_group_ids(request.user)
        for group in FriendGroup.objects.filter(id__in=group_ids):
            ensure_group_owner_is_member(group)
        qs = FriendMember.objects.filter(group_id__in=group_ids, is_active=True)
        group_id = request.query_params.get("group")
        if group_id:
            qs = qs.filter(group_id=group_id)
        return Response(FriendMemberSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        """Add a friend member and send invitation."""
        group_id = request.data.get("group")
        group = None
        if group_id:
            group = get_user_groups(request.user).filter(id=group_id).first()
        if not group:
            # Auto-resolve or create default friend circle for the user
            group = get_user_groups(request.user).first()
            if not group:
                group_name = f"{request.user.name or request.user.username or 'My'}'s Circle"
                group = FriendGroup.objects.create(
                    user=request.user,
                    created_by=request.user,
                    name=group_name,
                    description="Default friend circle",
                )
        if group:
            ensure_group_owner_is_member(group)
        
        data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
        data["group"] = group.id
        if "member_user" in data and not data["member_user"]:
            data.pop("member_user", None)
        if "user" in data and not data["user"]:
            data.pop("user", None)
        serializer = FriendMemberSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        member = serializer.save(user=request.user, created_by=request.user)

        # Send invitation if email provided
        if member.email and member.email.strip():
            email = member.email.strip()
            
            # Check if user already exists
            invited_user = None
            try:
                from django.contrib.auth import get_user_model
                User = get_user_model()
                invited_user = User.objects.get(email=email)
            except User.DoesNotExist:
                pass
            
            # Create invitation
            expires_at = timezone.now() + timedelta(days=7)
            invitation = FriendInvitation.objects.create(
                group=group,
                email=email,
                invited_by=request.user,
                invited_user=invited_user,
                expires_at=expires_at,
            )
            
            try:
                inviter_name = request.user.name or request.user.username or "A friend"
                send_friend_invitation_email(email, group.name, inviter_name, group.id, invitation.token)
            except Exception as e:
                print(f"Error sending friend invitation email to {email}: {e}")

        return Response(FriendMemberSerializer(member).data, status=status.HTTP_201_CREATED)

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


class FriendExpenseView(APIView):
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


class FriendSettlementView(APIView):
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


class FriendZoneSummaryView(APIView):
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
                    "month": item["month"].strftime("%Y-%m") if item["month"] else None,
                    "total": item["total"],
                }
                for item in monthly_expense
            ],
        }
        return Response(data, status=status.HTTP_200_OK)