"""Celery background tasks for the friends app."""

import logging

from celery import shared_task

from apps.friends.invitations import (
    _display_name,
    find_user_by_email,
    send_friend_invitation_email,
)
from apps.friends.models import FriendInvitation

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    name="friends.tasks.send_friend_invitation_email_task",
    max_retries=3,
    default_retry_delay=60,
)
def send_friend_invitation_email_task(self, invitation_id):
    """Send a pending friend group invitation email asynchronously.

    Passes only ``invitation_id`` through the broker so invitation tokens are
    never serialized into Redis/queue payloads.
    """
    invitation = (
        FriendInvitation.objects.select_related("group", "invited_by")
        .filter(id=invitation_id, status="PENDING")
        .first()
    )
    if not invitation:
        logger.info("Skipping friend invitation email task: invitation %s not pending", invitation_id)
        return {"status": "skipped", "invitation_id": invitation_id}

    if invitation.is_expired():
        logger.info("Skipping friend invitation email task: invitation %s expired", invitation_id)
        return {"status": "expired", "invitation_id": invitation_id}

    has_account = (
        invitation.invited_user_id is not None
        or find_user_by_email(invitation.email) is not None
    )

    success, error = send_friend_invitation_email(
        invitation.email,
        invitation.group.name,
        _display_name(invitation.invited_by),
        invitation.group_id,
        invitation.token,
        has_account=has_account,
        personal_message=invitation.message,
    )
    if not success:
        countdown = 60 * (2 ** self.request.retries)
        logger.warning(
            "Friend invitation email failed for invitation %s (attempt %s/%s); retrying in %ss",
            invitation_id,
            self.request.retries + 1,
            self.max_retries + 1,
            countdown,
        )
        raise self.retry(exc=RuntimeError(error or "Email send failed"), countdown=countdown)

    return {"status": "sent", "invitation_id": invitation_id}
