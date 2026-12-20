"""
HRM (Human Resource Management) models for organizations.

Design notes
------------
* Every record is scoped to an ``account.Organization``; views must always
  filter by the active organization (tenant isolation).
* Only ``Employee.name`` is mandatory – everything else is optional so an
  organization can start small and enrich records over time.
* Money is stored as ``Decimal`` to avoid floating point rounding issues.
* When a payroll / service payment is marked as *paid*, a matching
  ``expense.Expense`` row is created so it appears in the organization's
  expenses page.  The link is kept via ``expense`` FK (SET_NULL).
"""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models

ZERO = Decimal("0.00")
PERCENT_VALIDATORS = [
    MinValueValidator(Decimal("0")),
    MaxValueValidator(Decimal("100")),
]
NON_NEGATIVE = [MinValueValidator(Decimal("0"))]


class TimeStampedOrgModel(models.Model):
    organization = models.ForeignKey(
        "account.Organization",
        on_delete=models.CASCADE,
        related_name="+",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


# ---------------------------------------------------------------------------
# Setup: Departments & Roles
# ---------------------------------------------------------------------------


class Department(TimeStampedOrgModel):
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = '"hrm_data"."department"'
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "name"], name="hrm_unique_department_per_org"
            )
        ]

    def __str__(self):
        return self.name


class EmployeeRole(TimeStampedOrgModel):
    """Job role / designation (e.g. Accountant, Driver, Manager)."""

    name = models.CharField(max_length=150)
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = '"hrm_data"."employee_role"'
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "name"], name="hrm_unique_role_per_org"
            )
        ]

    def __str__(self):
        return self.name


# ---------------------------------------------------------------------------
# Employee
# ---------------------------------------------------------------------------


class EmploymentType(models.TextChoices):
    FULL_TIME = "FULL_TIME", "Full Time"
    PART_TIME = "PART_TIME", "Part Time"
    CONTRACT = "CONTRACT", "Contract"
    INTERN = "INTERN", "Intern"
    DAILY_WAGE = "DAILY_WAGE", "Daily Wage"


class EmployeeStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Active"
    ON_LEAVE = "ON_LEAVE", "On Leave"
    INACTIVE = "INACTIVE", "Inactive"
    TERMINATED = "TERMINATED", "Terminated"


class PayType(models.TextChoices):
    MONTHLY = "MONTHLY", "Monthly"
    DAILY = "DAILY", "Daily"
    HOURLY = "HOURLY", "Hourly"


class CitType(models.TextChoices):
    PERCENT = "PERCENT", "Percent of basic"
    FIXED = "FIXED", "Fixed amount"


class Gender(models.TextChoices):
    MALE = "MALE", "Male"
    FEMALE = "FEMALE", "Female"
    OTHER = "OTHER", "Other"


class Employee(TimeStampedOrgModel):
    # ---- Basic (only name is required) ----
    name = models.CharField(max_length=200)
    employee_code = models.CharField(max_length=50, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    phone = models.CharField(max_length=30, blank=True, default="")
    address = models.TextField(blank=True, default="")
    gender = models.CharField(
        max_length=10, choices=Gender.choices, blank=True, default=""
    )
    date_of_birth = models.DateField(null=True, blank=True)
    emergency_contact_name = models.CharField(max_length=200, blank=True, default="")
    emergency_contact_phone = models.CharField(max_length=30, blank=True, default="")

    # Optional link to a system login (for future self-service portal)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="hrm_employee_profiles",
    )

    # ---- Job ----
    department = models.ForeignKey(
        Department,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employees",
    )
    role = models.ForeignKey(
        EmployeeRole,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employees",
    )
    employment_type = models.CharField(
        max_length=20, choices=EmploymentType.choices, default=EmploymentType.FULL_TIME
    )
    status = models.CharField(
        max_length=20, choices=EmployeeStatus.choices, default=EmployeeStatus.ACTIVE
    )
    joined_date = models.DateField(null=True, blank=True)
    left_date = models.DateField(null=True, blank=True)

    # ---- Salary ----
    pay_type = models.CharField(
        max_length=10, choices=PayType.choices, default=PayType.MONTHLY
    )
    basic_salary = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=ZERO,
        validators=NON_NEGATIVE,
        help_text="Monthly basic salary (used when pay_type=MONTHLY)",
    )
    allowance = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=ZERO,
        validators=NON_NEGATIVE,
        help_text="Fixed monthly allowance (dearness, transport, etc.)",
    )
    daily_rate = models.DecimalField(
        max_digits=12, decimal_places=2, default=ZERO, validators=NON_NEGATIVE
    )
    hourly_rate = models.DecimalField(
        max_digits=12, decimal_places=2, default=ZERO, validators=NON_NEGATIVE
    )

    # ---- Statutory / Retirement ----
    pf_enabled = models.BooleanField(default=False)
    pf_employee_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("10.00"),
        validators=PERCENT_VALIDATORS,
    )
    pf_employer_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("10.00"),
        validators=PERCENT_VALIDATORS,
    )
    pf_number = models.CharField(max_length=50, blank=True, default="")

    cit_enabled = models.BooleanField(default=False)
    cit_type = models.CharField(
        max_length=10, choices=CitType.choices, default=CitType.FIXED
    )
    cit_value = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=ZERO,
        validators=NON_NEGATIVE,
        help_text="Percent of basic or fixed amount depending on cit_type",
    )
    cit_number = models.CharField(max_length=50, blank=True, default="")

    ssf_enabled = models.BooleanField(default=False)
    ssf_employee_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("11.00"),
        validators=PERCENT_VALIDATORS,
    )
    ssf_employer_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("20.00"),
        validators=PERCENT_VALIDATORS,
    )
    ssf_number = models.CharField(max_length=50, blank=True, default="")

    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=ZERO,
        validators=PERCENT_VALIDATORS,
        help_text="Default TDS % applied on taxable pay (can be overridden per payslip)",
    )
    pan_number = models.CharField(max_length=30, blank=True, default="")

    # ---- Bank ----
    bank_name = models.CharField(max_length=150, blank=True, default="")
    bank_account_name = models.CharField(max_length=200, blank=True, default="")
    bank_account_number = models.CharField(max_length=60, blank=True, default="")

    notes = models.TextField(blank=True, default="")

    class Meta:
        db_table = '"hrm_data"."employee"'
        ordering = ["name"]
        indexes = [
            models.Index(
                fields=["organization", "status"], name="hrm_emp_org_status_idx"
            ),
            models.Index(
                fields=["organization", "employment_type"], name="hrm_emp_org_type_idx"
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "employee_code"],
                condition=~models.Q(employee_code=""),
                name="hrm_unique_employee_code_per_org",
            )
        ]

    def __str__(self):
        return self.name


class DocumentType(models.TextChoices):
    CITIZENSHIP = "CITIZENSHIP", "Citizenship"
    NATIONAL_ID = "NATIONAL_ID", "National ID"
    PASSPORT = "PASSPORT", "Passport"
    PAN = "PAN", "PAN Card"
    DRIVING_LICENSE = "DRIVING_LICENSE", "Driving License"
    CONTRACT = "CONTRACT", "Employment Contract"
    ACADEMIC = "ACADEMIC", "Academic Certificate"
    OTHER = "OTHER", "Other"


class EmployeeDocument(models.Model):
    """Optional document details (metadata only) for an employee."""

    employee = models.ForeignKey(
        Employee, on_delete=models.CASCADE, related_name="documents"
    )
    document_type = models.CharField(
        max_length=30, choices=DocumentType.choices, default=DocumentType.OTHER
    )
    document_number = models.CharField(max_length=100, blank=True, default="")
    issued_by = models.CharField(max_length=200, blank=True, default="")
    issued_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"hrm_data"."employee_document"'
        ordering = ["document_type", "id"]

    def __str__(self):
        return f"{self.get_document_type_display()} - {self.employee.name}"


# ---------------------------------------------------------------------------
# Payroll
# ---------------------------------------------------------------------------


class PaymentStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    PAID = "PAID", "Paid"
    CANCELLED = "CANCELLED", "Cancelled"


class PaymentMethod(models.TextChoices):
    CASH = "CASH", "Cash"
    BANK_TRANSFER = "BANK_TRANSFER", "Bank Transfer"
    CHEQUE = "CHEQUE", "Cheque"
    MOBILE_WALLET = "MOBILE_WALLET", "Mobile Wallet"
    OTHER = "OTHER", "Other"


def _money(**kwargs):
    return models.DecimalField(max_digits=14, decimal_places=2, default=ZERO, **kwargs)


class Payroll(TimeStampedOrgModel):
    """A single payslip for one employee and one pay period."""

    employee = models.ForeignKey(
        Employee, on_delete=models.PROTECT, related_name="payrolls"
    )
    period_start = models.DateField()
    period_end = models.DateField()
    period_label = models.CharField(max_length=60, blank=True, default="")

    # Snapshot of how this employee was paid for the period
    pay_type = models.CharField(
        max_length=10, choices=PayType.choices, default=PayType.MONTHLY
    )
    rate = _money(help_text="Monthly basic / daily rate / hourly rate snapshot")
    units_worked = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=ZERO,
        validators=NON_NEGATIVE,
        help_text="Days or hours worked (for daily/hourly pay)",
    )

    # Earnings
    basic_amount = _money()
    allowance = _money()
    overtime = _money()
    bonus = _money()
    other_earnings = _money()
    gross_pay = _money()

    # Employee deductions
    pf_employee = _money()
    cit = _money()
    ssf_employee = _money()
    tax = _money()
    advance_deduction = _money()
    other_deductions = _money()
    total_deductions = _money()

    # Employer contributions (cost to the organization, not deducted)
    pf_employer = _money()
    ssf_employer = _money()

    net_pay = _money()
    total_cost = _money(help_text="gross_pay + employer contributions")

    status = models.CharField(
        max_length=12, choices=PaymentStatus.choices, default=PaymentStatus.DRAFT
    )
    payment_date = models.DateField(null=True, blank=True)
    payment_method = models.CharField(
        max_length=20, choices=PaymentMethod.choices, blank=True, default=""
    )
    expense = models.ForeignKey(
        "expense.Expense",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="hrm_payrolls",
    )
    remarks = models.TextField(blank=True, default="")

    class Meta:
        db_table = '"hrm_data"."payroll"'
        ordering = ["-period_start", "employee__name"]
        indexes = [
            models.Index(
                fields=["organization", "status"], name="hrm_payroll_org_status_idx"
            ),
            models.Index(
                fields=["organization", "period_start"],
                name="hrm_payroll_org_period_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "period_start", "period_end"],
                condition=~models.Q(status="CANCELLED"),
                name="hrm_unique_active_payroll_per_period",
            ),
            models.CheckConstraint(
                check=models.Q(period_end__gte=models.F("period_start")),
                name="hrm_payroll_period_valid",
            ),
        ]

    def __str__(self):
        return f"{self.employee.name} - {self.period_label or self.period_start}"


# ---------------------------------------------------------------------------
# Hired services (vehicles + drivers, etc.)
# ---------------------------------------------------------------------------


class ServiceType(models.TextChoices):
    VEHICLE_WITH_DRIVER = "VEHICLE_WITH_DRIVER", "Vehicle with Driver"
    VEHICLE_ONLY = "VEHICLE_ONLY", "Vehicle Only"
    DRIVER_ONLY = "DRIVER_ONLY", "Driver Only"
    WATER_SUPPLY = "WATER_SUPPLY", "Water Supply (Tanker / Jar / Bulk)"
    MACHINE_MAINTENANCE = "MACHINE_MAINTENANCE", "Machine & Equipment Maintenance"
    SECURITY_SERVICE = "SECURITY_SERVICE", "Security Guard / Surveillance"
    CLEANING_SANITATION = "CLEANING_SANITATION", "Cleaning & Housekeeping"
    IT_NETWORK_SUPPORT = "IT_NETWORK_SUPPORT", "IT & Network Maintenance"
    ELECTRIC_PLUMBING = "ELECTRIC_PLUMBING", "Electrical & Plumbing"
    OTHER = "OTHER", "Other Hired Service"


class RateType(models.TextChoices):
    PER_TRIP = "PER_TRIP", "Per Trip"
    PER_DAY = "PER_DAY", "Per Day"
    PER_MONTH = "PER_MONTH", "Per Month"
    PER_KM = "PER_KM", "Per KM"
    PER_HOUR = "PER_HOUR", "Per Hour"
    PER_UNIT = "PER_UNIT", "Per Unit / Jar / Tanker / Job"
    FIXED = "FIXED", "Fixed / Lump Sum"


class ServiceProvider(TimeStampedOrgModel):
    """An external person/company the organization hires as a service (vehicle, driver, water supply, machine maintenance, etc.)."""

    name = models.CharField(max_length=200)
    service_type = models.CharField(
        max_length=40,
        choices=ServiceType.choices,
        default=ServiceType.VEHICLE_WITH_DRIVER,
    )
    contact_person = models.CharField(max_length=200, blank=True, default="")
    phone = models.CharField(max_length=30, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    address = models.TextField(blank=True, default="")
    pan_number = models.CharField(max_length=30, blank=True, default="")

    rate_type = models.CharField(
        max_length=20, choices=RateType.choices, default=RateType.PER_MONTH
    )
    rate = _money(validators=NON_NEGATIVE)
    tds_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=ZERO, validators=PERCENT_VALIDATORS
    )
    contract_start = models.DateField(null=True, blank=True)
    contract_end = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    bank_name = models.CharField(max_length=150, blank=True, default="")
    bank_account_number = models.CharField(max_length=60, blank=True, default="")
    notes = models.TextField(blank=True, default="")

    class Meta:
        db_table = '"hrm_data"."service_provider"'
        ordering = ["name"]

    def __str__(self):
        return self.name


class VehicleType(models.TextChoices):
    CAR = "CAR", "Car"
    JEEP = "JEEP", "Jeep / SUV"
    VAN = "VAN", "Van"
    MICROBUS = "MICROBUS", "Micro Bus"
    BUS = "BUS", "Bus"
    PICKUP = "PICKUP", "Pickup"
    TRUCK = "TRUCK", "Truck"
    TIPPER = "TIPPER", "Tipper"
    BIKE = "BIKE", "Motorbike / Scooter"
    OTHER = "OTHER", "Other"


class ServiceVehicle(models.Model):
    """A vehicle (and its assigned driver) supplied by a service provider."""

    provider = models.ForeignKey(
        ServiceProvider, on_delete=models.CASCADE, related_name="vehicles"
    )
    vehicle_number = models.CharField(max_length=50, blank=True, default="")
    vehicle_type = models.CharField(
        max_length=20, choices=VehicleType.choices, blank=True, default=""
    )
    vehicle_model = models.CharField(max_length=100, blank=True, default="")
    driver_name = models.CharField(max_length=200, blank=True, default="")
    driver_phone = models.CharField(max_length=30, blank=True, default="")
    driver_license_number = models.CharField(max_length=60, blank=True, default="")
    license_expiry = models.DateField(null=True, blank=True)
    bluebook_expiry = models.DateField(null=True, blank=True)
    insurance_expiry = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True, default="")

    class Meta:
        db_table = '"hrm_data"."service_vehicle"'
        ordering = ["vehicle_number", "id"]

    def __str__(self):
        return self.vehicle_number or self.driver_name or f"Vehicle #{self.pk}"


class ServicePayment(TimeStampedOrgModel):
    """A bill / payment to a service provider for a period of usage."""

    provider = models.ForeignKey(
        ServiceProvider, on_delete=models.PROTECT, related_name="payments"
    )
    vehicle = models.ForeignKey(
        ServiceVehicle,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments",
    )
    period_start = models.DateField()
    period_end = models.DateField()
    rate_type = models.CharField(
        max_length=20, choices=RateType.choices, default=RateType.PER_MONTH
    )
    quantity = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("1.00"),
        validators=NON_NEGATIVE,
        help_text="Trips / days / months / km / hours / units / jars / jobs",
    )
    rate = _money(validators=NON_NEGATIVE)
    base_amount = _money()
    extra_charges = _money(
        validators=NON_NEGATIVE, help_text="Fuel, toll, parking, etc."
    )
    deductions = _money(validators=NON_NEGATIVE)
    gross_amount = _money()
    tds_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=ZERO, validators=PERCENT_VALIDATORS
    )
    tds_amount = _money()
    net_amount = _money()

    status = models.CharField(
        max_length=12, choices=PaymentStatus.choices, default=PaymentStatus.DRAFT
    )
    payment_date = models.DateField(null=True, blank=True)
    payment_method = models.CharField(
        max_length=20, choices=PaymentMethod.choices, blank=True, default=""
    )
    expense = models.ForeignKey(
        "expense.Expense",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="hrm_service_payments",
    )
    remarks = models.TextField(blank=True, default="")

    class Meta:
        db_table = '"hrm_data"."service_payment"'
        ordering = ["-period_start", "-id"]
        indexes = [
            models.Index(
                fields=["organization", "status"], name="hrm_svcpay_org_status_idx"
            ),
        ]
        constraints = [
            models.CheckConstraint(
                check=models.Q(period_end__gte=models.F("period_start")),
                name="hrm_service_payment_period_valid",
            ),
        ]

    def __str__(self):
        return f"{self.provider.name} - {self.period_start}"


# ---------------------------------------------------------------------------
# Staff Announcements / Notices & Quick-Response Polls (One-Way)
# ---------------------------------------------------------------------------


class StaffAnnouncement(TimeStampedOrgModel):
    """One-way announcement or quick-response poll from Admin/Manager to staff."""

    TYPE_CHOICES = [
        ("NOTICE", "Notice / Announcement"),
        ("POLL", "Meeting / Availability Poll"),
    ]

    title = models.CharField(max_length=200)
    message = models.TextField()
    announcement_type = models.CharField(
        max_length=20, choices=TYPE_CHOICES, default="NOTICE"
    )
    target_all = models.BooleanField(default=True)
    poll_options = models.JSONField(default=list, blank=True)
    event_time = models.CharField(max_length=100, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = '"hrm_data"."staff_announcement"'
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} ({self.organization.name})"


class StaffAnnouncementReceipt(models.Model):
    """Tracks read receipt and optional one-way poll/status response per employee."""

    announcement = models.ForeignKey(
        StaffAnnouncement,
        on_delete=models.CASCADE,
        related_name="receipts",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="announcement_receipts",
    )
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    response_option = models.CharField(max_length=100, blank=True, default="")
    response_note = models.CharField(max_length=255, blank=True, default="")
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = '"hrm_data"."staff_announcement_receipt"'
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["announcement", "recipient"],
                name="uniq_staff_announcement_recipient",
            ),
        ]

    def __str__(self):
        state = "Read" if self.is_read else "Unread"
        return f"{self.recipient} - {self.announcement.title} ({state})"
