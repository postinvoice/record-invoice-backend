from django.db import models
from django.conf import settings


class Family(models.Model):
    name = models.CharField(max_length=255)
    description = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="families_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"family_data"."family"'
        ordering = ["-created_at"]

    def __str__(self):
        return self.name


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

    family = models.ForeignKey(
        Family,
        on_delete=models.CASCADE,
        related_name="members",
        null=True,
        blank=True,
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="family_members",
    )
    member_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="family_members_as_member",
        null=True,
        blank=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="family_members_created",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=255)
    relation = models.CharField(
        max_length=20, choices=RELATION_CHOICES, default="OTHER"
    )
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
    paid_by = models.ForeignKey(
        FamilyMember,
        on_delete=models.SET_NULL,
        related_name="paid_transactions",
        null=True,
        blank=True,
    )
    transaction_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    category = models.CharField(max_length=100, null=True, blank=True)
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    transaction_date = models.DateField()
    transaction_bs_date = models.CharField(max_length=100, null=True, blank=True)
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

    def save(self, *args, **kwargs):
        if self.transaction_date:
            try:
                import nepali_datetime
                date_val = self.transaction_date
                if hasattr(date_val, "date"):
                    date_val = date_val.date()
                self.transaction_bs_date = str(
                    nepali_datetime.date.from_datetime_date(date_val)
                )
            except Exception:
                pass
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.get_transaction_type_display()} {self.amount} - {self.category}"


class FamilyExpense(models.Model):
    SCOPE_CHOICES = [
        ("PERSONAL", "Personal"),
        ("SHARED", "Shared / Family Group"),
    ]

    family = models.ForeignKey(
        Family,
        on_delete=models.CASCADE,
        related_name="expenses",
    )
    category = models.ForeignKey(
        "FamilyCategory",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="family_expenses",
    )
    name = models.CharField(max_length=255)
    description = models.TextField(null=True, blank=True)
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    expense_date = models.DateField()
    expense_bs_date = models.CharField(max_length=100, null=True, blank=True)
    paid_by = models.ForeignKey(
        FamilyMember,
        on_delete=models.SET_NULL,
        related_name="paid_family_expenses",
        null=True,
        blank=True,
    )
    payment_method = models.CharField(max_length=50, null=True, blank=True)
    scope = models.CharField(max_length=20, choices=SCOPE_CHOICES, default="SHARED")
    is_private = models.BooleanField(default=False)
    notes = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="family_expenses_created",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"family_data"."family_expense"'
        ordering = ["-expense_date"]

    def save(self, *args, **kwargs):
        if self.expense_date:
            try:
                import nepali_datetime
                date_val = self.expense_date
                if hasattr(date_val, "date"):
                    date_val = date_val.date()
                self.expense_bs_date = str(
                    nepali_datetime.date.from_datetime_date(date_val)
                )
            except Exception:
                pass
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} - {self.amount}"


class FamilyIncome(models.Model):
    SCOPE_CHOICES = [
        ("PERSONAL", "Personal"),
        ("SHARED", "Shared / Family Group"),
    ]

    family = models.ForeignKey(
        Family,
        on_delete=models.CASCADE,
        related_name="incomes",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="family_incomes",
        null=True,
        blank=True,
    )
    email = models.CharField(max_length=255, null=True, blank=True)
    category = models.ForeignKey(
        "FamilyCategory",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="family_incomes",
    )
    name = models.CharField(max_length=255)
    description = models.TextField(null=True, blank=True)
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    income_date = models.DateField()
    income_bs_date = models.CharField(max_length=100, null=True, blank=True)
    payment_method = models.CharField(max_length=50, null=True, blank=True)
    scope = models.CharField(max_length=20, choices=SCOPE_CHOICES, default="SHARED")
    is_private = models.BooleanField(default=False)
    notes = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="family_incomes_created",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"family_data"."family_income"'
        ordering = ["-income_date"]

    def save(self, *args, **kwargs):
        if not self.email and self.user and self.user.email:
            self.email = self.user.email
        elif not self.email and self.created_by and self.created_by.email:
            self.email = self.created_by.email

        if not self.user_id and self.created_by_id:
            self.user_id = self.created_by_id
        if self.income_date:
            try:
                import nepali_datetime
                date_val = self.income_date
                if hasattr(date_val, "date"):
                    date_val = date_val.date()
                self.income_bs_date = str(
                    nepali_datetime.date.from_datetime_date(date_val)
                )
            except Exception:
                pass
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} - {self.amount}"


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
    investment_type = models.CharField(
        max_length=30, choices=TYPE_CHOICES, default="OTHER"
    )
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


class KalimatiScrapeLog(models.Model):
    STATUS_CHOICES = [
        ("SUCCESS", "Success"),
        ("ERROR", "Error"),
        ("IN_PROGRESS", "In Progress"),
    ]

    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default="IN_PROGRESS"
    )
    lang = models.CharField(max_length=10, default="both")
    triggered_by = models.CharField(max_length=50, default="MANUAL")
    total_items = models.IntegerField(default=0)
    error_message = models.TextField(null=True, blank=True)
    step_logs = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = '"family_data"."kalimati_scrape_log"'
        ordering = ["-created_at"]

    def __str__(self):
        return f"Kalimati Scrape [{self.status}] ({self.lang}) at {self.created_at}"


class KalimatiPriceHistory(models.Model):
    commodity = models.CharField(max_length=255)
    unit = models.CharField(max_length=50)
    date = models.DateField()
    min_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    max_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    avg_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    min_price_str = models.CharField(max_length=50, null=True, blank=True)
    max_price_str = models.CharField(max_length=50, null=True, blank=True)
    avg_price_str = models.CharField(max_length=50, null=True, blank=True)
    lang = models.CharField(max_length=10, default="np")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = '"family_data"."kalimati_price_history"'
        unique_together = [("commodity", "date", "lang")]
        ordering = ["-date", "commodity"]

    def __str__(self):
        return f"{self.commodity} ({self.date}): Rs {self.avg_price}"
