from django.db import models
from django.conf import settings
import secrets


def generate_invitation_token():
    """Return a fresh, cryptographically secure invitation token.

    Must be a callable default: a literal default (e.g. ``uuid.uuid4().hex``
    evaluated at import time) gives every invitation the same token and the
    unique constraint then rejects every invitation after the first one.
    """
    return secrets.token_hex(16)


class FriendGroup(models.Model):
    """A friend zone / circle that groups shared expenses."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="friend_groups",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="friend_groups_created",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=255)
    description = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"friends_data"."friend_group"'
        ordering = ["-created_at"]

    def __str__(self):
        return self.name


class FriendInvitation(models.Model):
    """Invitation to join a friend group."""
    
    STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("ACCEPTED", "Accepted"),
        ("EXPIRED", "Expired"),
        ("REJECTED", "Rejected"),
    ]
    
    group = models.ForeignKey(
        FriendGroup,
        on_delete=models.CASCADE,
        related_name="invitations",
    )
    email = models.EmailField()
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="friend_invitations_sent",
    )
    invited_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="friend_invitations_received",
        null=True,
        blank=True,
    )
    token = models.CharField(max_length=64, unique=True, default=generate_invitation_token)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="PENDING")
    message = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField()
    
    class Meta:
        db_table = '"friends_data"."friend_invitation"'
        ordering = ["-created_at"]
        constraints = [
            # Only one *pending* invitation per group/email. Accepted, expired
            # and rejected invitations may accumulate so users can be re-invited.
            models.UniqueConstraint(
                fields=["group", "email"],
                condition=models.Q(status="PENDING"),
                name="uniq_pending_friend_invitation",
            ),
        ]
    
    def __str__(self):
        return f"Invitation to {self.group.name} for {self.email}"
    
    def is_expired(self):
        from django.utils import timezone
        return timezone.now() > self.expires_at
    
    def is_pending(self):
        return self.status == "PENDING" and not self.is_expired()


class FriendMember(models.Model):
    """A friend belonging to a friend zone."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="friend_members",
    )
    member_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="friend_memberships",
        null=True,
        blank=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="friend_members_created",
        null=True,
        blank=True,
    )
    group = models.ForeignKey(
        FriendGroup,
        on_delete=models.CASCADE,
        related_name="members",
    )
    name = models.CharField(max_length=255)
    phone = models.CharField(max_length=30, null=True, blank=True)
    email = models.EmailField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"friends_data"."friend_member"'
        ordering = ["-created_at"]
        unique_together = [("group", "member_user")]

    def __str__(self):
        return self.name


class FriendExpense(models.Model):
    """An expense paid by one friend and shared across the zone."""

    SPLIT_CHOICES = [
        ("EQUAL", "Equal"),
        ("UNEQUAL", "Unequal"),
        ("SHARES", "Shares"),
        ("PERCENTAGE", "Percentage"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="friend_expenses",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="friend_expenses_created",
        null=True,
        blank=True,
    )
    group = models.ForeignKey(
        FriendGroup,
        on_delete=models.CASCADE,
        related_name="expenses",
        null=True,
        blank=True,
    )
    paid_by = models.ForeignKey(
        FriendMember,
        on_delete=models.SET_NULL,
        related_name="expenses_paid",
        null=True,
        blank=True,
    )
    description = models.CharField(max_length=255)
    category = models.CharField(max_length=100, null=True, blank=True)
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    expense_date = models.DateField()
    split_type = models.CharField(max_length=20, choices=SPLIT_CHOICES, default="EQUAL")
    is_private = models.BooleanField(default=False)
    notes = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"friends_data"."friend_expense"'
        ordering = ["-expense_date", "-created_at"]

    def __str__(self):
        return f"{self.description} {self.amount}"


class FriendExpenseShare(models.Model):
    """The computed amount each friend owes for an expense."""

    expense = models.ForeignKey(
        FriendExpense,
        on_delete=models.CASCADE,
        related_name="shares",
    )
    friend = models.ForeignKey(
        FriendMember,
        on_delete=models.CASCADE,
        related_name="expense_shares",
    )
    # Raw input for SHARES / PERCENTAGE / UNEQUAL splits
    share_value = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    # Final amount this friend owes
    share_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0)

    class Meta:
        db_table = '"friends_data"."friend_expense_share"'
        unique_together = [("expense", "friend")]
        ordering = ["id"]

    def __str__(self):
        return f"{self.friend} owes {self.share_amount} for {self.expense}"


class FriendSettlement(models.Model):
    """A payment settling balances between two friends."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="friend_settlements",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="friend_settlements_created",
        null=True,
        blank=True,
    )
    group = models.ForeignKey(
        FriendGroup,
        on_delete=models.CASCADE,
        related_name="settlements",
    )
    from_friend = models.ForeignKey(
        FriendMember,
        on_delete=models.CASCADE,
        related_name="settlements_paid",
    )
    to_friend = models.ForeignKey(
        FriendMember,
        on_delete=models.CASCADE,
        related_name="settlements_received",
    )
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    settlement_date = models.DateField()
    payment_method = models.CharField(max_length=50, null=True, blank=True)
    notes = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = '"friends_data"."friend_settlement"'
        ordering = ["-settlement_date"]

    def __str__(self):
        return f"{self.from_friend} paid {self.to_friend} {self.amount}"
