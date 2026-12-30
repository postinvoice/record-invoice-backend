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
            return Decimal(delta_days) / Decimal("365") * Decimal("12")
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

    @property
    def projected_schedule(self):
        """Returns a 12-month projection using Nepali calendar months."""
        start = self.start_date
        if not start:
            start = self.created_at.date() if self.created_at else timezone.now().date()
            
        try:
            import nepali_datetime
        except ImportError:
            return []
            
        try:
            current_bs = nepali_datetime.date.from_datetime_date(start)
        except Exception:
            return []
            
        schedule = []
        annual_rate = self.interest_rate / Decimal(100)
        
        for i in range(1, 13):
            next_month = current_bs.month + 1
            next_year = current_bs.year
            if next_month > 12:
                next_month = 1
                next_year += 1
                
            next_bs = None
            for d in range(current_bs.day, 0, -1):
                try:
                    next_bs = nepali_datetime.date(next_year, next_month, d)
                    break
                except ValueError:
                    pass
                    
            if not next_bs:
                break
                
            next_ad = next_bs.to_datetime_date()
            days = (next_ad - current_bs.to_datetime_date()).days
            interest = (self.principal_amount * annual_rate * Decimal(days) / Decimal(365)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            
            schedule.append({
                "sn": i,
                "date_bs": str(next_bs),
                "date_ad": str(next_ad),
                "days": days,
                "opening_balance": str(self.principal_amount),
                "principal": "0.00",
                "interest": str(interest),
                "installment": str(interest),
                "closing_balance": str(self.principal_amount)
            })
            
            current_bs = next_bs
            
        return schedule

    @property
    def projected_yearly_interest(self) -> Decimal:
        schedule = self.projected_schedule
        if schedule:
            total = sum(Decimal(row["interest"]) for row in schedule)
            return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        annual_rate = self.interest_rate / Decimal(100)
        yearly = self.principal_amount * annual_rate
        return yearly.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def projected_monthly_interest(self) -> Decimal:
        monthly = self.projected_yearly_interest / Decimal(12)
        return monthly.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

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


# ---------------------------------------------------------------------------
# Asset Category
# ---------------------------------------------------------------------------

class AssetCategory(models.Model):
    """User/Organization-defined groupings for Fixed Assets (e.g., Vehicles, IT Hardware, Machinery)."""

    DEPRECIATION_METHOD_CHOICES = [
        ("straight_line", "Straight Line Method"),
        ("reducing_balance", "Reducing Balance Method (WDV)"),
        ("none", "No Depreciation"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="asset_categories",
    )
    organization = models.ForeignKey(
        "account.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="asset_categories",
    )
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=50, blank=True, null=True)
    description = models.TextField(blank=True)
    color = models.CharField(max_length=20, blank=True, default="#1E88E5")
    depreciation_method = models.CharField(
        max_length=30, choices=DEPRECIATION_METHOD_CHOICES, default="straight_line"
    )
    default_useful_life_years = models.IntegerField(default=5, null=True, blank=True)
    default_depreciation_rate = models.DecimalField(
        max_digits=7, decimal_places=4, default=Decimal("0.0000"),
        help_text="Annual depreciation rate in %"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"finance_data"."asset_category"'
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "name"],
                name="unique_asset_category_per_org",
            )
        ]

    def __str__(self):
        return self.name


# ---------------------------------------------------------------------------
# Fixed Asset
# ---------------------------------------------------------------------------

class FixedAsset(models.Model):
    """Fixed asset record for an organization (e.g. Property, Plant, Equipment, Vehicles)."""

    DEPRECIATION_METHOD_CHOICES = [
        ("straight_line", "Straight Line Method"),
        ("reducing_balance", "Reducing Balance Method (WDV)"),
        ("none", "No Depreciation"),
    ]
    STATUS_CHOICES = [
        ("active", "Active"),
        ("in_maintenance", "In Maintenance"),
        ("disposed", "Disposed"),
        ("sold", "Sold"),
        ("written_off", "Written Off"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        related_name="fixed_assets",
    )
    organization = models.ForeignKey(
        "account.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="fixed_assets",
    )
    category = models.ForeignKey(
        AssetCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assets",
    )
    party = models.ForeignKey(
        Party,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="supplied_assets",
        help_text="Supplier or Vendor from whom the asset was acquired",
    )

    name = models.CharField(max_length=255)
    asset_code = models.CharField(max_length=100, blank=True, null=True, help_text="Internal tracking/tag code")
    serial_number = models.CharField(max_length=100, blank=True, null=True)

    # ── Financial / Valuation ──────────────────────────────────────────────
    purchase_date = models.DateField(help_text="Date of acquisition")
    purchase_cost = models.DecimalField(
        max_digits=15, decimal_places=2,
        help_text="Initial acquisition / capitalized cost (excluding VAT if vatable)",
    )
    is_vatable = models.BooleanField(
        default=False,
        help_text="Whether this fixed asset is vatable",
    )
    vat_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("13.00"),
        help_text="VAT rate % (default 13% in Nepal)",
    )
    vat_amount = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal("0.00"),
        help_text="VAT amount paid on acquisition",
    )
    salvage_value = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal("0.00"),
        help_text="Estimated residual / scrap value at end of useful life",
    )
    useful_life_years = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("5.00"),
        help_text="Expected useful life in years",
    )
    depreciation_method = models.CharField(
        max_length=30, choices=DEPRECIATION_METHOD_CHOICES, default="straight_line"
    )
    depreciation_rate = models.DecimalField(
        max_digits=7, decimal_places=4, default=Decimal("0.0000"),
        help_text="Annual depreciation rate % (if 0, computed from useful life)",
    )

    # ── Status & Disposal ──────────────────────────────────────────────────
    status = models.CharField(
        max_length=30, choices=STATUS_CHOICES, default="active"
    )
    disposal_date = models.DateField(null=True, blank=True)
    disposal_amount = models.DecimalField(
        max_digits=15, decimal_places=2, null=True, blank=True,
        help_text="Proceeds from sale / disposal",
    )

    # ── Tracking & Metadata ────────────────────────────────────────────────
    location = models.CharField(max_length=255, blank=True, null=True)
    assigned_to = models.CharField(max_length=255, blank=True, null=True, help_text="Employee or Department")
    warranty_expiry_date = models.DateField(null=True, blank=True)
    description = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"finance_data"."fixed_asset"'
        ordering = ["-purchase_date", "-created_at"]

    def __str__(self):
        return f"{self.name} ({self.asset_code or 'No Code'})"

    def save(self, *args, **kwargs):
        if not self.is_vatable:
            self.vat_amount = Decimal("0.00")
        elif self.vat_amount is None or self.vat_amount < Decimal("0.00"):
            base = Decimal(str(self.purchase_cost or 0))
            rate = Decimal(str(self.vat_rate or 0))
            self.vat_amount = (base * rate / Decimal("100")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        super().save(*args, **kwargs)

    @property
    def total_cost_with_vat(self) -> Decimal:
        base = Decimal(str(self.purchase_cost or 0))
        vat = Decimal(str(self.vat_amount or 0)) if self.is_vatable else Decimal("0.00")
        return (base + vat).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def effective_depreciation_rate(self) -> Decimal:
        """Returns the annual rate % to apply."""
        if self.depreciation_rate and self.depreciation_rate > Decimal("0"):
            return self.depreciation_rate
        if self.useful_life_years and self.useful_life_years > Decimal("0"):
            return (Decimal("100") / self.useful_life_years).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        return Decimal("0.0000")

    @property
    def accumulated_depreciation(self) -> Decimal:
        """
        Total depreciation accrued to date.
        If manual/recorded depreciation logs exist, returns their sum.
        Otherwise, dynamically computes accumulated depreciation from purchase_date.
        """
        if self.depreciation_method == "none":
            return Decimal("0.00")

        # 1. If explicit depreciation logs exist, use them
        logged_sum = self.depreciations.aggregate(total=models.Sum("depreciation_amount"))["total"]
        if logged_sum is not None and logged_sum > Decimal("0"):
            return min(self.purchase_cost - self.salvage_value, logged_sum).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )

        # 2. Dynamic computation
        if not self.purchase_date:
            return Decimal("0.00")

        end_calc_date = self.disposal_date or date.today()
        if self.purchase_date >= end_calc_date:
            return Decimal("0.00")

        elapsed_days = Decimal((end_calc_date - self.purchase_date).days)
        elapsed_years = elapsed_days / Decimal("365.25")
        max_depreciable = max(Decimal("0.00"), self.purchase_cost - self.salvage_value)

        if self.depreciation_method == "straight_line":
            if self.useful_life_years and self.useful_life_years > Decimal("0"):
                annual_dep = max_depreciable / self.useful_life_years
            else:
                annual_dep = max_depreciable * (self.effective_depreciation_rate / Decimal("100"))
            total_dep = annual_dep * elapsed_years
            return min(max_depreciable, max(Decimal("0.00"), total_dep)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )

        elif self.depreciation_method == "reducing_balance":
            annual_rate = self.effective_depreciation_rate / Decimal("100")
            if annual_rate <= Decimal("0") or annual_rate >= Decimal("1"):
                annual_rate = Decimal("0.20")
            # WDV = Cost * (1 - r)^t
            remaining_value = self.purchase_cost * ((Decimal("1") - annual_rate) ** elapsed_years)
            remaining_value = max(self.salvage_value, remaining_value)
            total_dep = self.purchase_cost - remaining_value
            return min(max_depreciable, max(Decimal("0.00"), total_dep)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )

        return Decimal("0.00")

    @property
    def current_book_value(self) -> Decimal:
        """Net Book Value (Cost - Accumulated Depreciation)."""
        nbv = self.purchase_cost - self.accumulated_depreciation
        return max(self.salvage_value, nbv).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def is_warranty_active(self) -> bool:
        if not self.warranty_expiry_date:
            return False
        return self.warranty_expiry_date >= date.today()


# ---------------------------------------------------------------------------
# Asset Depreciation Log
# ---------------------------------------------------------------------------

class AssetDepreciation(models.Model):
    """Periodic depreciation ledger entry for a Fixed Asset."""

    asset = models.ForeignKey(
        FixedAsset,
        on_delete=models.CASCADE,
        related_name="depreciations",
    )
    period_date = models.DateField(help_text="Period end date for depreciation")
    fiscal_year = models.CharField(max_length=30, blank=True, null=True, help_text="e.g. 2026/2027")
    depreciation_amount = models.DecimalField(max_digits=15, decimal_places=2)
    accumulated_depreciation = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal("0.00"))
    book_value_after = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal("0.00"))
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = '"finance_data"."asset_depreciation"'
        ordering = ["-period_date"]

    def __str__(self):
        return f"{self.asset.name} - {self.depreciation_amount} on {self.period_date}"


