from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.friends.invitations import link_pending_invitations_to_user


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def attach_pending_friend_invitations(sender, instance, **kwargs):
    """Link any pending email invitations to a newly created or updated user."""
    if getattr(instance, "email", None):
        link_pending_invitations_to_user(instance)
