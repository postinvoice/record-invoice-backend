from django.db import models
from django.conf import settings
from decimal import Decimal, ROUND_HALF_UP
from datetime import date
from django.utils import timezone


class Family(models.Model):
    name = models.CharField(max_length=255)
    description = models.TextField(null=True, blank=True)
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
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"family_data"."family_income"'
        ordering = ["-income_date"]

    def save(self, *args, **kwargs):
        if not self.email and self.user and self.user.email:
            self.email = self.user.email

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
    STATUS_CHOICES = [
        ("ACTIVE", "Active"),
        ("SOLD", "Sold / Redeemed"),
        ("CLOSED", "Closed"),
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
    current_value = models.DecimalField(
        max_digits=15, decimal_places=2, default=0, null=True, blank=True
    )
    deduct_from_salary = models.BooleanField(default=False)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default="ACTIVE"
    )
    sale_amount = models.DecimalField(
        max_digits=15, decimal_places=2, null=True, blank=True
    )
    sale_date = models.DateField(null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    is_private = models.BooleanField(default=False)
    notes = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"family_data"."family_investment"'
        ordering = ["-created_at"]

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


class FamilyLiability(models.Model):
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
        on_delete=models.CASCADE,
        related_name="family_liabilities",
    )
    family = models.ForeignKey(
        Family,
        on_delete=models.CASCADE,
        related_name="liabilities",
        null=True,
        blank=True,
    )
    member = models.ForeignKey(
        FamilyMember,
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

    principal_amount = models.DecimalField(max_digits=14, decimal_places=2)
    interest_rate = models.DecimalField(
        max_digits=7, decimal_places=4, default=Decimal(0)
    )
    interest_type = models.CharField(
        max_length=20, choices=INTEREST_TYPE_CHOICES, default="compound"
    )
    interest_period = models.CharField(
        max_length=20, choices=INTEREST_PERIOD_CHOICES, default="monthly",
    )

    start_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)

    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default="active"
    )
    description = models.TextField(blank=True)
    is_private = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def _periods_elapsed(self, from_date: date, to_date: date) -> Decimal:
        if from_date >= to_date:
            return Decimal(0)
        delta_days = (to_date - from_date).days
        if self.interest_period == "daily":
            return Decimal(delta_days)
        elif self.interest_period == "monthly":
            return Decimal(delta_days) / Decimal(365) * Decimal(12)
        else:
            return Decimal(delta_days) / Decimal(365)

    def _rate_per_period(self) -> Decimal:
        annual = self.interest_rate / Decimal(100)
        if self.interest_period == "monthly":
            return annual / Decimal(12)
        elif self.interest_period == "daily":
            return annual / Decimal(365)
        return annual

    @property
    def total_paid(self) -> Decimal:
        from django.db.models import Sum
        result = self.payments.aggregate(total=Sum("amount"))["total"]
        return result or Decimal(0)

    @property
    def accrued_interest(self) -> Decimal:
        start = self.start_date
        if not start:
            start = self.created_at.date() if self.created_at else timezone.now().date()

        today = timezone.now().date()
        if start >= today:
            return Decimal(0)

        rate_per_period = self._rate_per_period()
        if rate_per_period == 0:
            return Decimal(0)

        payments = list(
            self.payments.order_by("payment_date").values_list("payment_date", "amount")
        )

        balance = self.principal_amount
        accrued = Decimal(0)
        cursor = start

        events = [(pdate, pamount) for pdate, pamount in payments if start <= pdate <= today]
        events.append((today, Decimal(0)))

        for event_date, payment_amount in events:
            if event_date <= cursor:
                balance = max(Decimal(0), balance - payment_amount)
                continue

            periods = self._periods_elapsed(cursor, event_date)
            base = balance + accrued

            if self.interest_type == "compound":
                # Convert to float for fractional power since Decimal doesn't support it well
                factor_float = (1.0 + float(rate_per_period)) ** float(periods)
                factor = Decimal(str(factor_float))
                interval_interest = (base * factor) - base
            else:
                interval_interest = base * rate_per_period * periods

            accrued += interval_interest
            cursor = event_date
            balance = max(Decimal(0), balance - payment_amount)

        return accrued.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def interest_breakdown(self):
        start = self.start_date
        if not start:
            start = self.created_at.date() if self.created_at else timezone.now().date()

        today = timezone.now().date()
        if start >= today:
            return []

        rate_per_period = self._rate_per_period()
        if rate_per_period == 0:
            return []

        payments = list(
            self.payments.order_by("payment_date").values_list("payment_date", "amount")
        )

        balance = self.principal_amount
        accrued = Decimal(0)
        cursor = start

        events = [(pdate, pamount) for pdate, pamount in payments if start <= pdate <= today]
        events.append((today, Decimal(0)))

        breakdown = []

        for event_date, payment_amount in events:
            if event_date <= cursor:
                balance = max(Decimal(0), balance - payment_amount)
                if payment_amount > 0:
                    breakdown.append({
                        "from_date": cursor.isoformat(),
                        "to_date": event_date.isoformat(),
                        "event": "payment",
                        "payment_amount": str(payment_amount),
                        "principal_balance": str(balance),
                        "accrued_interest": str(accrued.quantize(Decimal("0.01"))),
                        "interest_added": "0.00"
                    })
                continue

            periods = self._periods_elapsed(cursor, event_date)
            base = balance + accrued

            if self.interest_type == "compound":
                factor_float = (1.0 + float(rate_per_period)) ** float(periods)
                factor = Decimal(str(factor_float))
                interval_interest = (base * factor) - base
            else:
                interval_interest = base * rate_per_period * periods

            breakdown.append({
                "from_date": cursor.isoformat(),
                "to_date": event_date.isoformat(),
                "event": "interest_accrual",
                "days": (event_date - cursor).days,
                "base_amount": str(base.quantize(Decimal("0.01"))),
                "interest_added": str(interval_interest.quantize(Decimal("0.01"))),
                "accrued_interest_before": str(accrued.quantize(Decimal("0.01"))),
                "accrued_interest_after": str((accrued + interval_interest).quantize(Decimal("0.01"))),
                "principal_balance": str(balance.quantize(Decimal("0.01")))
            })

            accrued += interval_interest
            cursor = event_date
            balance = max(Decimal(0), balance - payment_amount)
            if payment_amount > 0:
                breakdown.append({
                    "from_date": event_date.isoformat(),
                    "to_date": event_date.isoformat(),
                    "event": "payment",
                    "payment_amount": str(payment_amount),
                    "principal_balance": str(balance.quantize(Decimal("0.01"))),
                    "accrued_interest": str(accrued.quantize(Decimal("0.01"))),
                    "interest_added": "0.00"
                })

        return breakdown

    @property
    def outstanding_balance(self) -> Decimal:
        total_owed = self.principal_amount + self.accrued_interest
        outstanding = total_owed - self.total_paid
        return max(Decimal(0), outstanding).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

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
        if self.outstanding_balance <= 0:
            self.status = "closed"
        elif self.due_date and timezone.now().date() > self.due_date:
            self.status = "overdue"
        else:
            self.status = "active"

    class Meta:
        db_table = '"family_data"."family_liability"'
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.liability_type})"


class FamilyLiabilityPayment(models.Model):
    PAYMENT_METHOD_CHOICES = (
        ("cash", "Cash"),
        ("bank_transfer", "Bank Transfer"),
        ("cheque", "Cheque"),
        ("mobile_banking", "Mobile Banking"),
        ("other", "Other"),
    )

    liability = models.ForeignKey(
        FamilyLiability,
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
        db_table = '"family_data"."family_liability_payment"'
        ordering = ["-payment_date"]

    def __str__(self):
        return f"Payment {self.amount} on {self.payment_date} -> {self.liability.name}"
