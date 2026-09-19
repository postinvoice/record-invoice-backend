from django.db import models
from django.conf import settings


class FamilyMember(models.Model):
    RELATION_CHOICES = [
        ("HEAD", "Head of Family"),
        ("SPOUSE", "Spouse"),
        ("SON", "Son"),
        ("DAUGHTER", "Daughter"),
        ("PARENT", "Parent"),
        ("SIBLING", "Sibling"),
        ("OTHER", "Other"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="family_members",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="family_members_created",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=255)
    relation = models.CharField(max_length=20, choices=RELATION_CHOICES, default="OTHER")
    date_of_birth = models.DateField(null=True, blank=True)
    phone = models.CharField(max_length=30, null=True, blank=True)
    email = models.EmailField(null=True, blank=True)
    is_dependent = models.BooleanField(default=False)
    notes = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"family_data"."family_member"'
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.get_relation_display()})"


class FamilyTransaction(models.Model):
    TYPE_CHOICES = [
        ("INCOME", "Income"),
        ("EXPENSE", "Expense"),
    ]
    SCOPE_CHOICES = [
        ("PERSONAL", "Personal"),
        ("SHARED", "Shared / Family Group"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="family_transactions",
    )
    member = models.ForeignKey(
        FamilyMember,
        on_delete=models.SET_NULL,
        related_name="transactions",
        null=True,
        blank=True,
    )
    transaction_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    category = models.CharField(max_length=100, null=True, blank=True)
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    transaction_date = models.DateField()
    payment_method = models.CharField(max_length=50, null=True, blank=True)
    scope = models.CharField(max_length=20, choices=SCOPE_CHOICES, default="PERSONAL")
    is_private = models.BooleanField(default=False)
    notes = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="family_transactions_created",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = '"family_data"."family_transaction"'
        ordering = ["-transaction_date"]

    def __str__(self):
        return f"{self.get_transaction_type_display()} {self.amount} - {self.category}"


class FamilyInvestment(models.Model):
    TYPE_CHOICES = [
        ("FIXED_DEPOSIT", "Fixed Deposit"),
        ("MUTUAL_FUND", "Mutual Fund"),
        ("STOCKS", "Stocks"),
        ("BONDS", "Bonds"),
        ("REAL_ESTATE", "Real Estate"),
        ("GOLD", "Gold / Jewellery"),
        ("INSURANCE", "Insurance"),
        ("BUSINESS", "Business"),
        ("OTHER", "Other"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="family_investments",
    )
    member = models.ForeignKey(
        FamilyMember,
        on_delete=models.SET_NULL,
        related_name="investments",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=255)
    investment_type = models.CharField(max_length=30, choices=TYPE_CHOICES, default="OTHER")
    invested_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    current_value = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    start_date = models.DateField(null=True, blank=True)
    is_private = models.BooleanField(default=False)
    notes = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="family_investments_created",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"family_data"."family_investment"'
        ordering = ["-created_at"]

    @property
    def gain_loss(self):
        return self.current_value - self.invested_amount

    def __str__(self):
        return f"{self.name} ({self.get_investment_type_display()})"


class FamilyBudget(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="family_budgets",
    )
    month = models.CharField(max_length=7)  # YYYY-MM
    category = models.CharField(max_length=100)
    limit_amount = models.DecimalField(max_digits=15, decimal_places=2)
    notes = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="family_budgets_created",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"family_data"."family_budget"'
        unique_together = [("user", "month", "category")]
        ordering = ["month", "category"]

    def __str__(self):
        return f"{self.category} ({self.month}): {self.limit_amount}"


class FamilyCategory(models.Model):
    TYPE_CHOICES = [
        ("INCOME", "Income"),
        ("EXPENSE", "Expense"),
    ]

    # Nullable so global default categories (user=None) continue to work
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="family_categories",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=200)
    description = models.TextField(null=True, blank=True)
    type = models.CharField(max_length=20, choices=TYPE_CHOICES, default="EXPENSE")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"family_data"."family_category"'
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.type})"