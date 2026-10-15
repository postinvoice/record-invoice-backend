"""
Business logic for HRM: payroll calculation, service payment calculation and
posting paid amounts into the organization's expenses.

Keeping this logic out of views/serializers makes it reusable (e.g. from a
Celery task for scheduled payroll runs) and easy to unit test.
"""

from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone

from apps.organization.expense.models import Category, Expense, ExpenseScope
from apps.organization.hrm.models import (
    CitType,
    Employee,
    PaymentStatus,
    PayType,
    Payroll,
    RateType,
    ServicePayment,
)

ZERO = Decimal("0.00")
HUNDRED = Decimal("100")

SALARY_CATEGORY_NAME = "Salary & Wages"
SERVICE_CATEGORY_NAME = "Hired Services & Vehicles"


def q2(value) -> Decimal:
    """Quantize to 2 decimal places (money)."""
    if value is None:
        return ZERO
    if not isinstance(value, Decimal):
        value = Decimal(str(value))
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def pct(base: Decimal, rate: Decimal) -> Decimal:
    return q2(Decimal(base) * Decimal(rate) / HUNDRED)


# ---------------------------------------------------------------------------
# Period helpers
# ---------------------------------------------------------------------------


def build_period_label(start: date, end: date) -> str:
    """Return a human friendly label in Bikram Sambat (Nepali) calendar."""
    try:
        import nepali_datetime

        bs_start = nepali_datetime.date.from_datetime_date(start)
        bs_end = nepali_datetime.date.from_datetime_date(end)
        if (bs_start.year, bs_start.month) == (bs_end.year, bs_end.month):
            month_label = bs_start.strftime("%B %Y")
            if bs_start.day == 1 and (end - start).days >= 27:
                return month_label
            return f"{month_label} ({bs_start.day}-{bs_end.day})"
        return f"{bs_start} to {bs_end}"
    except Exception:  # pragma: no cover - fall back to AD dates
        return f"{start.isoformat()} to {end.isoformat()}"


# ---------------------------------------------------------------------------
# Payroll calculation
# ---------------------------------------------------------------------------


def default_rate_for(employee: Employee) -> Decimal:
    if employee.pay_type == PayType.DAILY:
        return q2(employee.daily_rate)
    if employee.pay_type == PayType.HOURLY:
        return q2(employee.hourly_rate)
    return q2(employee.basic_salary)


def compute_payroll(employee: Employee, inputs: dict) -> dict:
    """
    Calculate a payslip for ``employee``.

    ``inputs`` may contain overrides: rate, units_worked, allowance, overtime,
    bonus, other_earnings, advance_deduction, other_deductions, tax_override.
    Returns a dict of all computed money fields (Decimals).
    """
    pay_type = employee.pay_type
    rate = q2(inputs["rate"]) if inputs.get("rate") is not None else default_rate_for(employee)
    units = Decimal(str(inputs.get("units_worked") or 0))

    if pay_type == PayType.MONTHLY:
        basic = rate
    else:
        basic = q2(rate * units)

    allowance = (
        q2(inputs["allowance"]) if inputs.get("allowance") is not None else q2(employee.allowance)
    )
    overtime = q2(inputs.get("overtime"))
    bonus = q2(inputs.get("bonus"))
    other_earnings = q2(inputs.get("other_earnings"))
    gross = q2(basic + allowance + overtime + bonus + other_earnings)

    # Retirement / social security contributions are calculated on basic.
    pf_employee = pct(basic, employee.pf_employee_rate) if employee.pf_enabled else ZERO
    pf_employer = pct(basic, employee.pf_employer_rate) if employee.pf_enabled else ZERO
    ssf_employee = pct(basic, employee.ssf_employee_rate) if employee.ssf_enabled else ZERO
    ssf_employer = pct(basic, employee.ssf_employer_rate) if employee.ssf_enabled else ZERO

    cit = ZERO
    if employee.cit_enabled:
        if employee.cit_type == CitType.PERCENT:
            cit = pct(basic, employee.cit_value)
        else:
            cit = q2(employee.cit_value)

    tax_override = inputs.get("tax_override")
    if tax_override is not None:
        tax = q2(tax_override)
    else:
        taxable = max(gross - pf_employee - cit - ssf_employee, ZERO)
        tax = pct(taxable, employee.tax_rate)

    advance = q2(inputs.get("advance_deduction"))
    other_deductions = q2(inputs.get("other_deductions"))
    total_deductions = q2(pf_employee + cit + ssf_employee + tax + advance + other_deductions)
    net = q2(gross - total_deductions)

    return {
        "pay_type": pay_type,
        "rate": rate,
        "units_worked": units,
        "basic_amount": basic,
        "allowance": allowance,
        "overtime": overtime,
        "bonus": bonus,
        "other_earnings": other_earnings,
        "gross_pay": gross,
        "pf_employee": pf_employee,
        "cit": cit,
        "ssf_employee": ssf_employee,
        "tax": tax,
        "advance_deduction": advance,
        "other_deductions": other_deductions,
        "total_deductions": total_deductions,
        "pf_employer": pf_employer,
        "ssf_employer": ssf_employer,
        "net_pay": net,
        "total_cost": q2(gross + pf_employer + ssf_employer),
    }


# ---------------------------------------------------------------------------
# Service payment calculation
# ---------------------------------------------------------------------------


def compute_service_payment(inputs: dict) -> dict:
    rate_type = inputs.get("rate_type") or RateType.PER_MONTH
    rate = q2(inputs.get("rate"))
    qty = Decimal(str(inputs.get("quantity") if inputs.get("quantity") is not None else 1))
    base = rate if rate_type == RateType.FIXED else q2(rate * qty)
    extra = q2(inputs.get("extra_charges"))
    deductions = q2(inputs.get("deductions"))
    gross = q2(base + extra - deductions)
    tds_rate = Decimal(str(inputs.get("tds_rate") or 0))
    # TDS is withheld on the service fee (not on reimbursed extra charges).
    tds_amount = pct(max(base - deductions, ZERO), tds_rate)
    return {
        "rate_type": rate_type,
        "rate": rate,
        "quantity": qty,
        "base_amount": base,
        "extra_charges": extra,
        "deductions": deductions,
        "gross_amount": gross,
        "tds_rate": tds_rate,
        "tds_amount": tds_amount,
        "net_amount": q2(gross - tds_amount),
    }


# ---------------------------------------------------------------------------
# Expense posting
# ---------------------------------------------------------------------------


def _get_category(name: str, description: str) -> Category:
    category = Category.objects.filter(name__iexact=name).first()
    if category:
        return category
    return Category.objects.create(name=name, description=description, category_type="Business")


def _aware_datetime(day: date) -> datetime:
    now_local = timezone.localtime(timezone.now())
    return timezone.make_aware(datetime.combine(day, now_local.time()))


def _fmt(value: Decimal) -> str:
    return f"{q2(value):,.2f}"


@transaction.atomic
def mark_payroll_paid(payroll: Payroll, user, payment_date: date, payment_method: str) -> Payroll:
    """Mark a payroll as paid and record the total cost as an org expense."""
    payroll = Payroll.objects.select_for_update().select_related("employee").get(pk=payroll.pk)
    if payroll.status != PaymentStatus.DRAFT:
        raise ValueError("Only draft payrolls can be marked as paid.")

    employee = payroll.employee
    label = payroll.period_label or build_period_label(payroll.period_start, payroll.period_end)
    remarks = (
        f"Gross {_fmt(payroll.gross_pay)} | Deductions {_fmt(payroll.total_deductions)} "
        f"(PF {_fmt(payroll.pf_employee)}, CIT {_fmt(payroll.cit)}, SSF {_fmt(payroll.ssf_employee)}, "
        f"Tax {_fmt(payroll.tax)}) | Net paid {_fmt(payroll.net_pay)} | Employer PF "
        f"{_fmt(payroll.pf_employer)}, Employer SSF {_fmt(payroll.ssf_employer)}"
    )
    expense = Expense.objects.create(
        organization=payroll.organization,
        user=user,
        scope=ExpenseScope.PERSONAL,
        date=_aware_datetime(payment_date),
        category=_get_category(SALARY_CATEGORY_NAME, "Employee salaries, wages and benefits"),
        name=f"Salary - {employee.name} ({label})"[:200],
        title=SALARY_CATEGORY_NAME,
        price=float(payroll.total_cost),
        total_amount=float(payroll.total_cost),
        remarks=remarks,
        description=f"HRM payroll #{payroll.pk}",
        shipping_charge="0",
    )
    payroll.status = PaymentStatus.PAID
    payroll.payment_date = payment_date
    payroll.payment_method = payment_method or ""
    payroll.expense = expense
    payroll.save(update_fields=["status", "payment_date", "payment_method", "expense", "updated_at"])
    return payroll


@transaction.atomic
def cancel_payroll(payroll: Payroll) -> Payroll:
    """Cancel a payroll. If it was paid, the linked expense is removed."""
    payroll = Payroll.objects.select_for_update().get(pk=payroll.pk)
    if payroll.status == PaymentStatus.CANCELLED:
        return payroll
    if payroll.expense_id:
        Expense.objects.filter(pk=payroll.expense_id, organization=payroll.organization).delete()
    payroll.status = PaymentStatus.CANCELLED
    payroll.expense = None
    payroll.save(update_fields=["status", "expense", "updated_at"])
    return payroll


@transaction.atomic
def mark_service_payment_paid(
    payment: ServicePayment, user, payment_date: date, payment_method: str
) -> ServicePayment:
    payment = (
        ServicePayment.objects.select_for_update()
        .select_related("provider", "vehicle")
        .get(pk=payment.pk)
    )
    if payment.status != PaymentStatus.DRAFT:
        raise ValueError("Only draft payments can be marked as paid.")

    provider = payment.provider
    vehicle = payment.vehicle
    label = build_period_label(payment.period_start, payment.period_end)
    vehicle_txt = f" [{vehicle}]" if vehicle else ""
    remarks = (
        f"{payment.get_rate_type_display()} {_fmt(payment.rate)} x {payment.quantity} = "
        f"{_fmt(payment.base_amount)} | Extra {_fmt(payment.extra_charges)} | Deductions "
        f"{_fmt(payment.deductions)} | TDS {_fmt(payment.tds_amount)} | Net paid {_fmt(payment.net_amount)}"
    )
    # The full gross amount is the organization's cost (TDS is paid to tax office).
    expense = Expense.objects.create(
        organization=payment.organization,
        user=user,
        scope=ExpenseScope.PERSONAL,
        date=_aware_datetime(payment_date),
        category=_get_category(SERVICE_CATEGORY_NAME, "Hired vehicles, drivers and other services"),
        name=f"Service - {provider.name}{vehicle_txt} ({label})"[:200],
        title=SERVICE_CATEGORY_NAME,
        price=float(payment.gross_amount),
        total_amount=float(payment.gross_amount),
        remarks=remarks,
        description=f"HRM service payment #{payment.pk}",
        shipping_charge="0",
    )
    payment.status = PaymentStatus.PAID
    payment.payment_date = payment_date
    payment.payment_method = payment_method or ""
    payment.expense = expense
    payment.save(update_fields=["status", "payment_date", "payment_method", "expense", "updated_at"])
    return payment


@transaction.atomic
def cancel_service_payment(payment: ServicePayment) -> ServicePayment:
    payment = ServicePayment.objects.select_for_update().get(pk=payment.pk)
    if payment.status == PaymentStatus.CANCELLED:
        return payment
    if payment.expense_id:
        Expense.objects.filter(pk=payment.expense_id, organization=payment.organization).delete()
    payment.status = PaymentStatus.CANCELLED
    payment.expense = None
    payment.save(update_fields=["status", "expense", "updated_at"])
    return payment


# ---------------------------------------------------------------------------
# Default Departments & Roles Setup
# ---------------------------------------------------------------------------

DEFAULT_DEPARTMENTS = [
    {
        "name": "Administration & Operations",
        "description": "General office management, administration, and organizational operations.",
    },
    {
        "name": "Finance & Accounts",
        "description": "Bookkeeping, billing, payroll processing, tax compliance, and financial reporting.",
    },
    {
        "name": "Sales & Marketing",
        "description": "Business development, client management, promotions, and sales pipeline.",
    },
    {
        "name": "Logistics & Transport",
        "description": "Fleet management, hired vehicles, driver coordination, and order delivery.",
    },
    {
        "name": "Human Resources",
        "description": "Recruitment, employee onboarding, policies, benefits, and staff welfare.",
    },
    {
        "name": "Information Technology",
        "description": "IT infrastructure, computer networks, digital security, and technical support.",
    },
    {
        "name": "Maintenance & Facilities",
        "description": "Equipment servicing, machine maintenance, water supply, electricity, and facility upkeep.",
    },
    {
        "name": "Customer Support",
        "description": "Customer inquiry handling, client service, and dispute resolution.",
    },
]

DEFAULT_ROLES = [
    {
        "name": "General Manager",
        "description": "Overall operational management and team leadership.",
    },
    {
        "name": "Operations Manager",
        "description": "Directing day-to-day operations and field logistics.",
    },
    {
        "name": "Accountant",
        "description": "Handling financial transactions, VAT ledgers, invoices, and payroll.",
    },
    {
        "name": "Sales Executive",
        "description": "Managing client relations, quotations, and revenue generation.",
    },
    {
        "name": "Driver",
        "description": "Operating vehicles for passenger transport, field duties, and deliveries.",
    },
    {
        "name": "Maintenance & Machine Technician",
        "description": "Servicing machines, factory equipment, generators, and preventive maintenance.",
    },
    {
        "name": "Facility & Utility Supervisor",
        "description": "Managing water supply, building maintenance, plumbing, and utilities.",
    },
    {
        "name": "Logistics & Delivery Assistant",
        "description": "Handling goods transit, warehouse inventory, and courier operations.",
    },
    {
        "name": "Office Assistant",
        "description": "Managing front desk, office supplies, and administrative support.",
    },
    {
        "name": "HR Officer",
        "description": "Managing employee profiles, leave tracking, and compliance documentation.",
    },
    {
        "name": "IT Support Technician",
        "description": "Maintaining office computers, printers, and network systems.",
    },
]


def seed_default_departments_and_roles(organization, created_by=None):
    """Seed standard departments and roles for an organization if not already present."""
    from apps.organization.hrm.models import Department, EmployeeRole

    created_depts = []
    for dept_data in DEFAULT_DEPARTMENTS:
        dept, _ = Department.objects.get_or_create(
            organization=organization,
            name=dept_data["name"],
            defaults={
                "description": dept_data["description"],
                "created_by": created_by,
                "is_active": True,
            },
        )
        created_depts.append(dept)

    created_roles = []
    for role_data in DEFAULT_ROLES:
        role, _ = EmployeeRole.objects.get_or_create(
            organization=organization,
            name=role_data["name"],
            defaults={
                "description": role_data["description"],
                "created_by": created_by,
                "is_active": True,
            },
        )
        created_roles.append(role)

    return created_depts, created_roles

