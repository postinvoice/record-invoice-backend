"""
Email invitations for friend zones (groups).

A friend can be invited by email whether or not they already have an account:

* If an account with that email exists, the invitation is linked to it
  (``invited_user``) and shows up in their pending invitations right away.
* If no account exists, an email is sent asking them to sign up with that
  email address. Once they register, the pending invitation is matched by
  email (see ``link_pending_invitations_to_user``) and they can accept it.
"""

import logging
import urllib.parse
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.html import escape

from apps.friends.models import (
    FriendInvitation,
    FriendMember,
    generate_invitation_token,
)

logger = logging.getLogger(__name__)

INVITATION_TTL_DAYS = 7
MAX_INVITES_PER_REQUEST = 20
MAX_MESSAGE_LENGTH = 500


def normalize_email(value):
    """Return a lower-cased, validated email or ``None`` if invalid."""
    if not isinstance(value, str):
        return None
    email = value.strip().lower()
    if not email or len(email) > 254:
        return None
    try:
        validate_email(email)
    except ValidationError:
        return None
    return email


def parse_email_list(raw):
    """Accept a list, a list of ``{"email": ...}`` dicts or a comma separated string.

    Returns ``(valid_emails, invalid_values)`` with duplicates removed.
    """
    if isinstance(raw, str):
        raw = [part for part in raw.split(",")]
    if not isinstance(raw, (list, tuple)):
        return [], []

    valid, invalid, seen = [], [], set()
    for item in raw:
        value = item.get("email") if isinstance(item, dict) else item
        if isinstance(value, str) and not value.strip():
            continue
        email = normalize_email(value)
        if not email:
            invalid.append(str(value)[:254])
            continue
        if email not in seen:
            seen.add(email)
            valid.append(email)
    return valid, invalid


def find_user_by_email(email):
    User = get_user_model()
    return User.objects.filter(email__iexact=email).order_by("id").first()


def _display_name(user):
    return (
        getattr(user, "name", None)
        or getattr(user, "first_name", None)
        or getattr(user, "username", None)
        or "A friend"
    )


def send_friend_invitation_email(
    email,
    group_name,
    inviter_name,
    group_id,
    token,
    has_account=True,
    personal_message=None,
):
    """Send the invitation email. Returns ``(success, error_message)``."""
    frontend_url = getattr(settings, "FRONTEND_URL", "http://localhost:9200").rstrip(
        "/"
    )

    params = urllib.parse.urlencode(
        {
            "token": token,
            "group_id": group_id,
            "group_name": group_name,
            "email": email,
            "has_account": "1" if has_account else "0",
        }
    )
    accept_link = f"{frontend_url}/#/friends/accept-invite?{params}"

    if has_account:
        action_text = "Log in with this email address and accept the invitation to join the group."
        button_text = "Accept Invitation"
    else:
        action_text = (
            "You don't have a Record Invoice account yet. Create a free account using "
            "this email address, and the invitation will be waiting for you."
        )
        button_text = "Sign Up & Join"

    subject = f"{inviter_name} invited you to join {group_name} on Record Invoice"

    personal_block_text = (
        f'Message from {inviter_name}:\n"{personal_message}"\n\n'
        if personal_message
        else ""
    )
    message = (
        f"Hello,\n\n"
        f'{inviter_name} has invited you to join the friend group "{group_name}" on Record Invoice '
        f"to share and split expenses.\n\n"
        f"{personal_block_text}"
        f"{action_text}\n\n"
        f"{accept_link}\n\n"
        f"Your invitation token: {token}\n"
        f"This invitation will expire in {INVITATION_TTL_DAYS} days.\n\n"
        f"If you did not expect this invitation, you can safely ignore this email.\n\n"
        f"Kind regards,\n"
        f"Record Invoice\n"
    )

    personal_block_html = ""
    if personal_message:
        personal_block_html = (
            '<blockquote style="margin: 16px 0; padding: 12px 16px; border-left: 4px solid #2563eb; '
            'background: #f9fafb; color: #374151; font-size: 14px;">'
            f"{escape(personal_message)}</blockquote>"
        )

    html_message = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 24px; border: 1px solid #e5e7eb; border-radius: 8px; background-color: #ffffff;">
        <h2 style="color: #111827; margin-top: 0;">Record Invoice</h2>
        <p style="color: #4b5563; font-size: 15px;">Hello,</p>
        <p style="color: #4b5563; font-size: 15px;">
            <strong>{escape(inviter_name)}</strong> has invited you to join <strong>{escape(group_name)}</strong> on Record Invoice to share and split expenses.
        </p>
        {personal_block_html}
        <p style="color: #4b5563; font-size: 15px;">{escape(action_text)}</p>
        <div style="background-color: #f3f4f6; padding: 16px 20px; border-radius: 6px; margin: 20px 0;">
            <p style="margin: 0 0 8px 0; font-size: 14px; color: #374151;"><strong>Group:</strong> {escape(group_name)}</p>
            <p style="margin: 0; font-size: 13px; color: #6b7280;">Expires in {INVITATION_TTL_DAYS} days</p>
        </div>
        <p style="margin: 24px 0;">
            <a href="{escape(accept_link)}" style="display: inline-block; padding: 12px 24px; background-color: #2563eb; color: #ffffff; text-decoration: none; border-radius: 6px; font-weight: 600; font-size: 15px;">{escape(button_text)}</a>
        </p>
        <p style="color: #6b7280; font-size: 13px;">Or copy and paste this token into your dashboard: <code style="background: #e5e7eb; padding: 2px 6px; border-radius: 4px; font-weight: bold;">{escape(token)}</code></p>
        <p style="color: #6b7280; font-size: 13px; margin-top: 24px;">If you did not expect this invitation, you can safely ignore this email.</p>
        <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 20px 0;" />
        <p style="color: #9ca3af; font-size: 12px; margin-bottom: 0;">Kind regards,<br>Record Invoice Team</p>
    </div>
    """

    try:
        sender = getattr(settings, "DEFAULT_FROM_EMAIL", None)
        if not sender or sender == "webmaster@localhost":
            sender = (
                getattr(settings, "EMAIL_HOST_USER", None) or "onboarding@resend.dev"
            )
        send_mail(subject, message, sender, [email], html_message=html_message)
        return True, None
    except Exception:  # noqa: BLE001 - surface a generic error, log the details
        logger.exception(
            "Failed to send friend invitation email for group %s", group_id
        )
        return False, "Could not send the invitation email. Please try again later."


def invite_email_to_group(group, email, inviter, message=None, resend=False):
    """Create (or refresh) a pending invitation for ``email`` and email it.

    Returns a result dict describing what happened for this email.
    """
    raw_email = email
    email = normalize_email(email)
    if not email:
        return {
            "email": str(raw_email or "")[:254],
            "status": "invalid",
            "detail": "Invalid email address.",
        }

    if inviter.email and inviter.email.strip().lower() == email:
        return {
            "email": email,
            "status": "invalid",
            "detail": "You cannot invite yourself.",
        }

    invited_user = find_user_by_email(email)
    has_account = invited_user is not None

    # Already an active (linked) member of this group?
    member_q = FriendMember.objects.filter(group=group, is_active=True)
    if has_account and member_q.filter(member_user=invited_user).exists():
        return {
            "email": email,
            "status": "already_member",
            "has_account": True,
            "detail": "User is already a member of this group.",
        }

    message = (message or "").strip()[:MAX_MESSAGE_LENGTH] or None
    now = timezone.now()
    expires_at = now + timedelta(days=INVITATION_TTL_DAYS)

    with transaction.atomic():
        invitation = (
            FriendInvitation.objects.select_for_update()
            .filter(group=group, email__iexact=email, status="PENDING")
            .first()
        )
        if invitation and not invitation.is_expired() and not resend:
            return {
                "email": email,
                "status": "pending",
                "has_account": has_account,
                "invitation_id": invitation.id,
                "detail": "Invitation already sent.",
            }

        if invitation:
            # Refresh an expired (or explicitly re-sent) pending invitation.
            invitation.token = generate_invitation_token()
            invitation.expires_at = expires_at
            invitation.invited_by = inviter
            invitation.invited_user = invited_user
            if message:
                invitation.message = message
            invitation.save(
                update_fields=[
                    "token",
                    "expires_at",
                    "invited_by",
                    "invited_user",
                    "message",
                ]
            )
        else:
            try:
                with transaction.atomic():
                    invitation = FriendInvitation.objects.create(
                        group=group,
                        email=email,
                        invited_by=inviter,
                        invited_user=invited_user,
                        message=message,
                        expires_at=expires_at,
                    )
            except IntegrityError:
                # A concurrent request created the pending invitation first.
                return {
                    "email": email,
                    "status": "pending",
                    "has_account": has_account,
                    "detail": "Invitation already sent.",
                }

    def _enqueue():
        from apps.friends.tasks import send_friend_invitation_email_task

        try:
            send_friend_invitation_email_task.delay(invitation.id)
        except Exception:  # noqa: BLE001 - fallback to direct send if broker is down
            logger.warning(
                "Celery broker unavailable for invitation %s; falling back to direct send",
                invitation.id,
            )
            send_friend_invitation_email(
                email,
                group.name,
                _display_name(inviter),
                group.id,
                invitation.token,
                has_account=has_account,
                personal_message=message,
            )

    transaction.on_commit(_enqueue)

    return {
        "email": email,
        "has_account": has_account,
        "invitation_id": invitation.id,
        "expires_at": invitation.expires_at,
        "status": "sent",
        "queued": True,
        "detail": (
            "Invitation queued for email delivery."
            if has_account
            else "No account found for this email. An invitation to sign up and join has been queued."
        ),
    }


def link_pending_invitations_to_user(user):
    """Attach pending invitations sent to ``user.email`` to the (new) account."""
    if not user or not getattr(user, "email", None):
        return 0
    return FriendInvitation.objects.filter(
        email__iexact=user.email.strip(),
        status="PENDING",
        invited_user__isnull=True,
        expires_at__gt=timezone.now(),
    ).update(invited_user=user)
