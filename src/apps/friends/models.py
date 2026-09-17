from django.db import models
from django.conf import settings


class FriendGroup(models.Model):
    """A friend zone / circle that groups shared expenses."""

    organization = models.ForeignKey(
        "account.Organization",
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


class FriendMember(models.Model):
    """A friend belonging to a friend zone."""

    organization = models.ForeignKey(
        "account.Organization",
        on_delete=models.CASCADE,
        related_name="friend_members",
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

    organization = models.ForeignKey(
        "account.Organization",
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

    organization = models.ForeignKey(
        "account.Organization",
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
