from django.db import models
from django.conf import settings
from decimal import Decimal, ROUND_HALF_UP
from datetime import date


# ---------------------------------------------------------------------------
# Party
# ---------------------------------------------------------------------------

class Party(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        related_name="finance_party",
    )
    organization = models.ForeignKey(
        "account.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="finance_parties",
    )
    name = models.CharField(max_length=255)
    is_customer = models.BooleanField(default=False)
    is_supplier = models.BooleanField(default=False)
    is_bank = models.BooleanField(default=False)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)

    class Meta:
        db_table = '"finance_data"."party"'
        constraints = [
            models.UniqueConstraint(
                fields=["name", "email", "phone", "address", "organization"],
                name="unique_party",
            )
        ]

    def __str__(self):
        return self.name


# ---------------------------------------------------------------------------
# Liability Category
# ---------------------------------------------------------------------------

class LiabilityCategory(models.Model):
    """User-defined groupings for liabilities (e.g. Bank Loan, Personal Debt)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="liability_categories",
    )
    organization = models.ForeignKey(
        "account.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="liability_categories",
    )
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    color = models.CharField(max_length=20, blank=True, default="#5C6BC0")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = '"finance_data"."liability_category"'
        constraints = [
            models.UniqueConstraint(
                fields=["user", "organization", "name"],
                name="unique_liability_category_per_port",
            )
        ]

    def __str__(self):
        return self.name


# ---------------------------------------------------------------------------
# Loan / Liability
# ---------------------------------------------------------------------------

class Liability(models.Model):
    """A loan or obligation that accrues compound interest on the reducing balance.

    Interest logic
    ──────────────
    outstanding_balance = principal_amount − Σ payments
    accrued_interest    = computed dynamically based on periods elapsed since
                          start_date (or last payment date) at the stated rate.

    Compound interest is charged on (outstanding_balance + unpaid_accrued_interest),
    so every payment truly reduces the base used for future interest.
    """

    INTEREST_TYPE_CHOICES = [
        ("simple", "Simple Interest"),
        ("compound", "Compound Interest"),
    ]
    INTEREST_PERIOD_CHOICES = [
        ("daily", "Daily"),
        ("monthly", "Monthly"),
        ("yearly", "Yearly"),
    ]
    LIABILITY_TYPE_CHOICES = [
        ("loan", "Loan"),
        ("payable", "Accounts Payable"),
        ("tax", "Tax Payable"),
        ("other", "Other"),
    ]
    STATUS_CHOICES = [
        ("active", "Active"),
        ("closed", "Closed"),
        ("overdue", "Overdue"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        related_name="finance_liability",
    )
    organization = models.ForeignKey(
        "account.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="finance_liabilities",
    )
    category = models.ForeignKey(
        LiabilityCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="liabilities",
    )
    party = models.ForeignKey(
        Party,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="liabilities",
    )

    name = models.CharField(max_length=255)
    lender_name = models.CharField(max_length=255, blank=True)
    liability_type = models.CharField(
        max_length=50, choices=LIABILITY_TYPE_CHOICES, default="loan"
    )

    # ── Financial fields ───────────────────────────────────────────────────
    principal_amount = models.DecimalField(
        max_digits=14, decimal_places=2,
        help_text="Original borrowed amount",
    )
    interest_rate = models.DecimalField(
        max_digits=7, decimal_places=4, default=Decimal("0"),
        help_text="Annual interest rate as a percentage (e.g. 12 for 12%)",
    )
    interest_type = models.CharField(
        max_length=20, choices=INTEREST_TYPE_CHOICES, default="compound"
    )
    interest_period = models.CharField(
        max_length=20, choices=INTEREST_PERIOD_CHOICES, default="monthly",
        help_text="Period at which interest compounds/accrues",
    )

    # ── Dates ──────────────────────────────────────────────────────────────
    start_date = models.DateField(
        null=True, blank=True,
        help_text="Date when loan was taken / interest begins",
    )
    due_date = models.DateField(null=True, blank=True)

    # ── Status ─────────────────────────────────────────────────────────────
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default="active"
    )
    description = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # ── Helpers ────────────────────────────────────────────────────────────

    def _periods_elapsed(self, from_date: date, to_date: date) -> Decimal:
        """Return number of full interest periods between two dates."""
        if from_date >= to_date:
            return Decimal("0")
        delta_days = (to_date - from_date).days
        if self.interest_period == "daily":
            return Decimal(delta_days)
        elif self.interest_period == "monthly":
            return Decimal(delta_days) / Decimal("30.4375")
        else:  # yearly
            return Decimal(delta_days) / Decimal("365")

    def _rate_per_period(self) -> Decimal:
        """Annual rate → rate per interest period (as a fraction, not %)."""
        annual = self.interest_rate / Decimal("100")
        if self.interest_period == "monthly":
            return annual / Decimal("12")
        elif self.interest_period == "daily":
            return annual / Decimal("365")
        return annual  # yearly

    @property
    def total_paid(self) -> Decimal:
        """Sum of all recorded payments."""
        from django.db.models import Sum
        result = self.payments.aggregate(total=Sum("amount"))["total"]
        return result or Decimal("0")

    @property
    def accrued_interest(self) -> Decimal:
        """
        Compute total interest accrued from start_date to today using a
        payment-event timeline so each payment reduces the base for future interest.

        Algorithm
        ─────────
        1. Build a sorted list of payment events between start_date and today.
        2. For each interval [prev_event, next_event], compute interest on the
           outstanding balance at that point.
        3. Compound: interest accrues on (balance + previously unpaid interest).
        """
        if not self.start_date:
            return Decimal("0")

        today = date.today()
        if self.start_date >= today:
            return Decimal("0")

        rate_per_period = self._rate_per_period()
        if rate_per_period == 0:
            return Decimal("0")

        # Build sorted payment timeline
        payments = list(
            self.payments.order_by("payment_date").values_list("payment_date", "amount")
        )

        balance = self.principal_amount   # reduces as payments come in
        accrued = Decimal("0")            # unpaid interest so far
        cursor = self.start_date

        events = [(pdate, pamount) for pdate, pamount in payments if self.start_date <= pdate <= today]
        events.append((today, Decimal("0")))  # sentinel

        for event_date, payment_amount in events:
            if event_date <= cursor:
                # Apply payment that happened before or at cursor
                balance = max(Decimal("0"), balance - payment_amount)
                continue

            periods = self._periods_elapsed(cursor, event_date)
            base = balance + accrued   # compound on outstanding + unpaid interest

            if self.interest_type == "compound":
                # A = base × (1 + r)^n − base
                factor = (Decimal("1") + rate_per_period) ** periods
                interval_interest = (base * factor) - base
            else:
                # Simple: I = base × r × n
                interval_interest = base * rate_per_period * periods

            accrued += interval_interest
            cursor = event_date

            # Apply payment to balance (payments reduce principal balance)
            balance = max(Decimal("0"), balance - payment_amount)

        return accrued.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def outstanding_balance(self) -> Decimal:
        """Principal remaining + accrued unpaid interest − payments already applied."""
        total_owed = self.principal_amount + self.accrued_interest
        outstanding = total_owed - self.total_paid
        return max(Decimal("0"), outstanding).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def update_status(self):
        """Auto-update status based on balance and due date."""
        if self.outstanding_balance <= 0:
            self.status = "closed"
        elif self.due_date and date.today() > self.due_date:
            self.status = "overdue"
        else:
            self.status = "active"

    class Meta:
        db_table = '"finance_data"."liability"'
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.liability_type})"


# ---------------------------------------------------------------------------
# Liability Payment
# ---------------------------------------------------------------------------

class LiabilityPayment(models.Model):
    """Records a single repayment against a Liability.

    Each payment reduces the outstanding balance used for future interest
    calculations — no denormalised 'paid_amount' field needed on Liability.
    """

    PAYMENT_METHOD_CHOICES = [
        ("cash", "Cash"),
        ("bank_transfer", "Bank Transfer"),
        ("cheque", "Cheque"),
        ("mobile_banking", "Mobile Banking"),
        ("other", "Other"),
    ]

    liability = models.ForeignKey(
        Liability,
        on_delete=models.CASCADE,
        related_name="payments",
    )
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    payment_date = models.DateField()
    payment_method = models.CharField(
        max_length=50, choices=PAYMENT_METHOD_CHOICES, default="cash"
    )
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = '"finance_data"."liability_payment"'
        ordering = ["-payment_date"]

    def __str__(self):
        return f"Payment {self.amount} on {self.payment_date} → {self.liability.name}"

