"""One-way Staff Announcements / Notices & Quick-Response Poll APIs."""

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.account.models import OrganizationMember, User, get_active_organization
from apps.organization.hrm.models import StaffAnnouncement, StaffAnnouncementReceipt

DEFAULT_POLL_OPTIONS = ["Available", "15 mins late", "Not Available"]


def _get_org_role(user, org) -> str | None:
    if not user or not org:
        return None
    if org.user_id == user.id:
        return "OWNER"
    member = OrganizationMember.objects.filter(organization=org, user=user).first()
    return member.role if member else None


def _is_manager(role: str | None) -> bool:
    return role in ("OWNER", "ADMIN")


def _org_staff_users(org):
    """Return list of (user, role) for all members + owner of the organization."""
    seen = {}
    if org.user_id:
        seen[org.user_id] = (org.user, "OWNER")
    members = (
        OrganizationMember.objects.filter(organization=org)
        .select_related("user")
        .order_by("id")
    )
    for m in members:
        if m.user_id not in seen:
            seen[m.user_id] = (m.user, m.role)
    return list(seen.values())


def _serialize_receipt(receipt: StaffAnnouncementReceipt, role_map: dict):
    u = receipt.recipient
    return {
        "id": receipt.id,
        "recipient_id": u.id,
        "recipient_name": u.name or u.username or u.email,
        "recipient_email": u.email,
        "recipient_role": role_map.get(u.id, "MEMBER"),
        "is_read": receipt.is_read,
        "read_at": receipt.read_at.isoformat() if receipt.read_at else None,
        "response_option": receipt.response_option,
        "response_note": receipt.response_note,
        "responded_at": receipt.responded_at.isoformat() if receipt.responded_at else None,
    }


def _serialize_announcement(ann: StaffAnnouncement, user, is_manager: bool, role_map: dict):
    receipts = list(ann.receipts.all())
    my_receipt = next((r for r in receipts if r.recipient_id == user.id), None)
    read_count = sum(1 for r in receipts if r.is_read)
    responded_count = sum(1 for r in receipts if r.response_option or r.response_note)

    poll_tally = {}
    if ann.announcement_type == "POLL":
        for opt in ann.poll_options or []:
            poll_tally[opt] = 0
        for r in receipts:
            if r.response_option:
                poll_tally[r.response_option] = poll_tally.get(r.response_option, 0) + 1

    sender = ann.created_by
    data = {
        "id": ann.id,
        "title": ann.title,
        "message": ann.message,
        "announcement_type": ann.announcement_type,
        "target_all": ann.target_all,
        "poll_options": ann.poll_options or [],
        "event_time": ann.event_time,
        "created_by_id": sender.id if sender else None,
        "created_by_name": (sender.name or sender.username or sender.email) if sender else "Manager",
        "created_at": ann.created_at.isoformat(),
        "total_recipients": len(receipts),
        "read_count": read_count,
        "responded_count": responded_count,
        "poll_tally": poll_tally,
        "my_receipt": _serialize_receipt(my_receipt, role_map) if my_receipt else None,
    }
    if is_manager:
        data["receipts"] = [_serialize_receipt(r, role_map) for r in receipts]
    return data


class StaffAnnouncementListCreateView(APIView):
    """List announcements (manager sees all + read receipts; staff sees targeted notices)
    and allow Admin/Owner to create new one-way announcements or polls.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        org = get_active_organization(request.user, request=request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)

        role = _get_org_role(request.user, org)
        is_mgr = _is_manager(role)
        staff_pairs = _org_staff_users(org)
        role_map = {u.id: r for u, r in staff_pairs}

        qs = (
            StaffAnnouncement.objects.filter(organization=org, is_active=True)
            .select_related("created_by")
            .prefetch_related("receipts__recipient")
        )
        if not is_mgr:
            qs = qs.filter(receipts__recipient=request.user).distinct()

        items = [_serialize_announcement(ann, request.user, is_mgr, role_map) for ann in qs[:100]]
        unread_count = sum(
            1 for item in items if item["my_receipt"] and not item["my_receipt"]["is_read"]
        )

        staff_list = [
            {
                "id": u.id,
                "name": u.name or u.username or u.email,
                "email": u.email,
                "role": r,
            }
            for u, r in staff_pairs
        ]

        return Response(
            {
                "can_manage": is_mgr,
                "user_role": role or "VIEWER",
                "unread_count": unread_count,
                "announcements": items,
                "staff_members": staff_list if is_mgr else [],
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        org = get_active_organization(request.user, request=request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)

        role = _get_org_role(request.user, org)
        if not _is_manager(role):
            return Response(
                {"error": "Only Admin or Owner can send staff announcements."},
                status=status.HTTP_403_FORBIDDEN,
            )

        title = str(request.data.get("title") or "").strip()[:200]
        message = str(request.data.get("message") or "").strip()
        if not title or not message:
            return Response(
                {"error": "Title and message are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ann_type = str(request.data.get("announcement_type") or "NOTICE").strip().upper()
        if ann_type not in ("NOTICE", "POLL"):
            ann_type = "NOTICE"

        target_all = bool(request.data.get("target_all", True))
        event_time = str(request.data.get("event_time") or "").strip()[:100]

        raw_options = request.data.get("poll_options")
        if ann_type == "POLL":
            if isinstance(raw_options, list) and raw_options:
                poll_options = [str(o).strip()[:100] for o in raw_options if str(o).strip()][:8]
            else:
                poll_options = list(DEFAULT_POLL_OPTIONS)
        else:
            poll_options = []

        staff_pairs = _org_staff_users(org)
        role_map = {u.id: r for u, r in staff_pairs}
        valid_user_ids = {u.id for u, _ in staff_pairs}

        if target_all:
            # Target all org members (excluding sender unless sender is the only member)
            recipient_ids = [uid for uid in valid_user_ids if uid != request.user.id]
            if not recipient_ids:
                recipient_ids = [request.user.id]
        else:
            raw_ids = request.data.get("recipient_ids") or []
            if not isinstance(raw_ids, list) or not raw_ids:
                return Response(
                    {"error": "Please select at least one employee or choose 'All Staff'."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            recipient_ids = []
            for rid in raw_ids:
                try:
                    rid_int = int(rid)
                except (TypeError, ValueError):
                    continue
                if rid_int in valid_user_ids and rid_int not in recipient_ids:
                    recipient_ids.append(rid_int)
            if not recipient_ids:
                return Response(
                    {"error": "No valid organization staff members selected."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        with transaction.atomic():
            ann = StaffAnnouncement.objects.create(
                organization=org,
                created_by=request.user,
                title=title,
                message=message,
                announcement_type=ann_type,
                target_all=target_all,
                poll_options=poll_options,
                event_time=event_time,
            )
            users_map = User.objects.in_bulk(recipient_ids)
            StaffAnnouncementReceipt.objects.bulk_create(
                [
                    StaffAnnouncementReceipt(announcement=ann, recipient=users_map[uid])
                    for uid in recipient_ids
                    if uid in users_map
                ]
            )

        ann = (
            StaffAnnouncement.objects.filter(pk=ann.pk)
            .select_related("created_by")
            .prefetch_related("receipts__recipient")
            .first()
        )
        return Response(
            _serialize_announcement(ann, request.user, True, role_map),
            status=status.HTTP_201_CREATED,
        )


class StaffAnnouncementDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        org = get_active_organization(request.user, request=request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        if not _is_manager(_get_org_role(request.user, org)):
            return Response(
                {"error": "Only Admin or Owner can delete announcements."},
                status=status.HTTP_403_FORBIDDEN,
            )
        ann = StaffAnnouncement.objects.filter(pk=pk, organization=org, is_active=True).first()
        if not ann:
            return Response({"error": "Announcement not found."}, status=status.HTTP_404_NOT_FOUND)
        ann.is_active = False
        ann.save(update_fields=["is_active", "updated_at"])
        return Response({"message": "Announcement removed."}, status=status.HTTP_200_OK)


class StaffAnnouncementMarkReadView(APIView):
    """Employee marks an announcement as read; manager sees the read receipt."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        org = get_active_organization(request.user, request=request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        receipt = StaffAnnouncementReceipt.objects.filter(
            announcement_id=pk,
            announcement__organization=org,
            announcement__is_active=True,
            recipient=request.user,
        ).select_related("recipient").first()
        if not receipt:
            return Response(
                {"error": "Announcement not found for your account."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if not receipt.is_read:
            receipt.is_read = True
            receipt.read_at = timezone.now()
            receipt.save(update_fields=["is_read", "read_at"])

        role_map = {u.id: r for u, r in _org_staff_users(org)}
        return Response(
            {
                "message": "Marked as read.",
                "receipt": _serialize_receipt(receipt, role_map),
            },
            status=status.HTTP_200_OK,
        )


class StaffAnnouncementRespondView(APIView):
    """Employee submits a one-way poll choice and/or short status note (e.g. '15 mins late')."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        org = get_active_organization(request.user, request=request)
        if not org:
            return Response({"error": "No active organization found."}, status=status.HTTP_400_BAD_REQUEST)
        receipt = StaffAnnouncementReceipt.objects.filter(
            announcement_id=pk,
            announcement__organization=org,
            announcement__is_active=True,
            recipient=request.user,
        ).select_related("recipient", "announcement").first()
        if not receipt:
            return Response(
                {"error": "Announcement not found for your account."},
                status=status.HTTP_404_NOT_FOUND,
            )

        response_option = str(request.data.get("response_option") or "").strip()[:100]
        response_note = str(request.data.get("response_note") or "").strip()[:255]
        if not response_option and not response_note:
            return Response(
                {"error": "Please choose a response option or enter a short status note."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        now = timezone.now()
        receipt.response_option = response_option
        receipt.response_note = response_note
        receipt.responded_at = now
        if not receipt.is_read:
            receipt.is_read = True
            receipt.read_at = now
        receipt.save(
            update_fields=["response_option", "response_note", "responded_at", "is_read", "read_at"]
        )

        role_map = {u.id: r for u, r in _org_staff_users(org)}
        return Response(
            {
                "message": "Response submitted.",
                "receipt": _serialize_receipt(receipt, role_map),
            },
            status=status.HTTP_200_OK,
        )
