from datetime import date
from decimal import Decimal
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

from apps.account.models import Organization, OrganizationMember
from apps.organization.expense.models import Expense
from apps.organization.hrm.models import (
    CitType,
    Department,
    Employee,
    EmployeeRole,
    EmployeeStatus,
    EmploymentType,
    PaymentStatus,
    Payroll,
    RateType,
    ServicePayment,
    ServiceProvider,
    ServiceType,
    ServiceVehicle,
)

User = get_user_model()


class HRMSystemTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="hrm_admin",
            email="hrmadmin@example.com",
            password="Password123!",
        )
        self.org = Organization.objects.create(
            name="Apex Enterprises",
            user=self.user,
        )
        self.member = OrganizationMember.objects.create(
            organization=self.org,
            user=self.user,
            role="OWNER",
        )
        self.user.active_organization = self.org
        self.user.save()

        self.client.force_authenticate(user=self.user)
        self.headers = {
            "HTTP_X_ORGANIZATION_ID": str(self.org.id),
        }

    # -----------------------------------------------------------------------
    # Employee Tests
    # -----------------------------------------------------------------------

    def test_create_employee_with_only_name(self):
        """Only name is the compulsory field; all other fields are optional."""
        url = "/api/hrm/employees/"
        data = {
            "name": "Ram Bahadur",
        }
        res = self.client.post(url, data, format="json", **self.headers)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["name"], "Ram Bahadur")
        self.assertEqual(res.data["status"], EmployeeStatus.ACTIVE)
        self.assertEqual(res.data["employment_type"], EmploymentType.FULL_TIME)
        self.assertEqual(Decimal(res.data["basic_salary"]), Decimal("0.00"))

        emp = Employee.objects.get(id=res.data["id"])
        self.assertEqual(emp.organization, self.org)
        self.assertEqual(emp.name, "Ram Bahadur")

    def test_create_employee_without_name_fails(self):
        url = "/api/hrm/employees/"
        data = {
            "phone": "9800000000",
        }
        res = self.client.post(url, data, format="json", **self.headers)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", res.data)

    def test_create_employee_with_full_details_and_optional_documents(self):
        # Create department and role first
        dept = Department.objects.create(organization=self.org, name="Operations")
        role = EmployeeRole.objects.create(organization=self.org, name="Logistics Manager")

        url = "/api/hrm/employees/"
        data = {
            "name": "Sita Sharma",
            "employee_code": "EMP-001",
            "email": "sita@example.com",
            "phone": "9841234567",
            "department": dept.id,
            "role": role.id,
            "employment_type": EmploymentType.FULL_TIME,
            "basic_salary": "50000.00",
            "allowance": "10000.00",
            "pf_enabled": True,
            "pf_employee_rate": "10.00",
            "pf_employer_rate": "10.00",
            "pf_number": "PF-9999",
            "cit_enabled": True,
            "cit_type": CitType.PERCENT,
            "cit_value": "5.00",
            "cit_number": "CIT-8888",
            "tax_rate": "1.00",
            "pan_number": "PAN-123456789",
            "bank_name": "Nabil Bank",
            "bank_account_number": "001002003004005",
            "documents": [
                {
                    "document_type": "CITIZENSHIP",
                    "document_number": "27-01-70-12345",
                    "issued_by": "Kathmandu DAO",
                    "issued_date": "2020-01-15",
                },
                {
                    "document_type": "PAN",
                    "document_number": "123456789",
                },
            ],
        }
        res = self.client.post(url, data, format="json", **self.headers)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["name"], "Sita Sharma")
        self.assertEqual(res.data["department_name"], "Operations")
        self.assertEqual(res.data["role_name"], "Logistics Manager")
        self.assertEqual(len(res.data["documents"]), 2)

    def test_part_time_employee_and_filtering(self):
        Employee.objects.create(
            organization=self.org,
            name="Part Time Helper",
            employment_type=EmploymentType.PART_TIME,
            hourly_rate=Decimal("300.00"),
        )
        Employee.objects.create(
            organization=self.org,
            name="Full Time Accountant",
            employment_type=EmploymentType.FULL_TIME,
            basic_salary=Decimal("40000.00"),
        )

        res = self.client.get("/api/hrm/employees/?employment_type=PART_TIME", **self.headers)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        # Check that only part-time employee is returned
        results = res.data.get("results", res.data)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Part Time Helper")

    # -----------------------------------------------------------------------
    # Payroll & Expense Integration Tests
    # -----------------------------------------------------------------------

    def test_payroll_calculation_and_mark_paid_creates_expense(self):
        emp = Employee.objects.create(
            organization=self.org,
            name="Bikash Thapa",
            employment_type=EmploymentType.FULL_TIME,
            basic_salary=Decimal("60000.00"),
            allowance=Decimal("10000.00"),
            pf_enabled=True,
            pf_employee_rate=Decimal("10.00"),
            pf_employer_rate=Decimal("10.00"),
            cit_enabled=True,
            cit_type=CitType.FIXED,
            cit_value=Decimal("5000.00"),
            tax_rate=Decimal("1.00"),
        )

        # 1. Create a draft payroll
        url = "/api/hrm/payrolls/"
        data = {
            "employee": emp.id,
            "period_start": "2026-09-17",
            "period_end": "2026-10-16",
            "overtime": "2000.00",
            "bonus": "5000.00",
        }
        res = self.client.post(url, data, format="json", **self.headers)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        payroll_id = res.data["id"]

        # Basic = 60,000; Allowance = 10,000; Overtime = 2,000; Bonus = 5,000 => Gross = 77,000
        # PF employee (10% of 60k) = 6,000; Employer PF = 6,000
        # CIT fixed = 5,000
        # Taxable = 77,000 - 6,000 - 5,000 = 66,000. Tax (1%) = 660
        # Total deductions = 6,000 + 5,000 + 660 = 11,660
        # Net pay = 77,000 - 11,660 = 65,340
        # Total cost to org = Gross (77,000) + Employer PF (6,000) = 83,000
        self.assertEqual(Decimal(res.data["gross_pay"]), Decimal("77000.00"))
        self.assertEqual(Decimal(res.data["pf_employee"]), Decimal("6000.00"))
        self.assertEqual(Decimal(res.data["cit"]), Decimal("5000.00"))
        self.assertEqual(Decimal(res.data["tax"]), Decimal("660.00"))
        self.assertEqual(Decimal(res.data["total_deductions"]), Decimal("11660.00"))
        self.assertEqual(Decimal(res.data["net_pay"]), Decimal("65340.00"))
        self.assertEqual(Decimal(res.data["pf_employer"]), Decimal("6000.00"))
        self.assertEqual(Decimal(res.data["total_cost"]), Decimal("83000.00"))
        self.assertEqual(res.data["status"], PaymentStatus.DRAFT)
        self.assertIsNone(res.data["expense"])

        # Check that no Expense row exists yet
        self.assertFalse(Expense.objects.filter(organization=self.org).exists())

        # 2. Mark payroll as PAID
        pay_url = f"/api/hrm/payrolls/{payroll_id}/pay/"
        pay_data = {
            "payment_date": "2026-10-16",
            "payment_method": "BANK_TRANSFER",
        }
        pay_res = self.client.post(pay_url, pay_data, format="json", **self.headers)
        self.assertEqual(pay_res.status_code, status.HTTP_200_OK)
        self.assertEqual(pay_res.data["status"], PaymentStatus.PAID)
        self.assertIsNotNone(pay_res.data["expense"])

        # 3. Check Expense was created in Organization Expenses page!
        expense = Expense.objects.get(id=pay_res.data["expense"])
        self.assertEqual(expense.organization, self.org)
        self.assertEqual(expense.category.name, "Salary & Wages")
        self.assertEqual(Decimal(str(expense.total_amount)), Decimal("83000.00"))
        self.assertIn("Salary - Bikash Thapa", expense.name)
        self.assertIn("Net paid 65,340.00", expense.remarks)

        # 4. Expense is visible via ExpenseView API
        exp_res = self.client.get("/api/expense/expense/", **self.headers)
        self.assertEqual(exp_res.status_code, status.HTTP_200_OK)
        exp_list = exp_res.data if isinstance(exp_res.data, list) else exp_res.data.get("results", [])
        self.assertTrue(any("Salary - Bikash Thapa" in e["name"] for e in exp_list))

    def test_cancel_payroll_removes_linked_expense(self):
        emp = Employee.objects.create(
            organization=self.org,
            name="Kiran Adhikari",
            basic_salary=Decimal("30000.00"),
        )
        payroll_res = self.client.post(
            "/api/hrm/payrolls/",
            {
                "employee": emp.id,
                "period_start": "2026-09-01",
                "period_end": "2026-09-30",
            },
            format="json",
            **self.headers,
        )
        pid = payroll_res.data["id"]

        # Pay it
        self.client.post(
            f"/api/hrm/payrolls/{pid}/pay/",
            {"payment_date": "2026-09-30", "payment_method": "CASH"},
            format="json",
            **self.headers,
        )
        self.assertEqual(Expense.objects.filter(organization=self.org).count(), 1)

        # Cancel it
        cancel_res = self.client.post(f"/api/hrm/payrolls/{pid}/cancel/", {}, **self.headers)
        self.assertEqual(cancel_res.status_code, status.HTTP_200_OK)
        self.assertEqual(cancel_res.data["status"], PaymentStatus.CANCELLED)

        # Linked expense must be deleted from organization expenses
        self.assertEqual(Expense.objects.filter(organization=self.org).count(), 0)

    # -----------------------------------------------------------------------
    # Hired Services (Vehicle & Driver) Tests
    # -----------------------------------------------------------------------

    def test_manage_service_provider_with_vehicle_and_driver(self):
        """Manage people/companies we hire as service, like vehicle & driver."""
        url = "/api/hrm/service-providers/"
        data = {
            "name": "Everest Transport & Logistics",
            "service_type": ServiceType.VEHICLE_WITH_DRIVER,
            "contact_person": "Sunil Gurung",
            "phone": "9851000000",
            "rate_type": RateType.PER_MONTH,
            "rate": "75000.00",
            "tds_rate": "1.50",
            "vehicles": [
                {
                    "vehicle_number": "Ba 2 Kha 1234",
                    "vehicle_type": "VAN",
                    "driver_name": "Hari Bahadur",
                    "driver_phone": "9812345678",
                    "driver_license_number": "01-02-123456",
                }
            ],
        }
        res = self.client.post(url, data, format="json", **self.headers)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["name"], "Everest Transport & Logistics")
        self.assertEqual(len(res.data["vehicles"]), 1)
        self.assertEqual(res.data["vehicles"][0]["driver_name"], "Hari Bahadur")
        self.assertEqual(res.data["vehicles"][0]["vehicle_number"], "Ba 2 Kha 1234")

    def test_service_payment_mark_paid_creates_expense(self):
        provider = ServiceProvider.objects.create(
            organization=self.org,
            name="Shrestha Tour & Vehicle Service",
            service_type=ServiceType.VEHICLE_WITH_DRIVER,
            rate_type=RateType.PER_DAY,
            rate=Decimal("4000.00"),
            tds_rate=Decimal("1.50"),
        )
        vehicle = ServiceVehicle.objects.create(
            provider=provider,
            vehicle_number="Ba 3 Cha 9999",
            driver_name="Gopal Krishna",
        )

        # Create service payment for 5 days of vehicle+driver service
        url = "/api/hrm/service-payments/"
        data = {
            "provider": provider.id,
            "vehicle": vehicle.id,
            "period_start": "2026-10-01",
            "period_end": "2026-10-05",
            "quantity": "5.00",
            "extra_charges": "1500.00",  # Toll & parking
        }
        res = self.client.post(url, data, format="json", **self.headers)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        payment_id = res.data["id"]

        # Base = 4,000 * 5 = 20,000; Extra = 1,500 => Gross = 21,500
        # TDS (1.5% of 20,000 base) = 300
        # Net amount = 21,500 - 300 = 21,200
        self.assertEqual(Decimal(res.data["base_amount"]), Decimal("20000.00"))
        self.assertEqual(Decimal(res.data["gross_amount"]), Decimal("21500.00"))
        self.assertEqual(Decimal(res.data["tds_amount"]), Decimal("300.00"))
        self.assertEqual(Decimal(res.data["net_amount"]), Decimal("21200.00"))

        # Mark paid
        pay_res = self.client.post(
            f"/api/hrm/service-payments/{payment_id}/pay/",
            {"payment_date": "2026-10-06", "payment_method": "BANK_TRANSFER"},
            format="json",
            **self.headers,
        )
        self.assertEqual(pay_res.status_code, status.HTTP_200_OK)
        self.assertEqual(pay_res.data["status"], PaymentStatus.PAID)

        # Check expense was created
        expense = Expense.objects.get(id=pay_res.data["expense"])
        self.assertEqual(expense.organization, self.org)
        self.assertEqual(expense.category.name, "Hired Services & Vehicles")
        self.assertEqual(Decimal(str(expense.total_amount)), Decimal("21500.00"))
        self.assertIn("Shrestha Tour & Vehicle Service", expense.name)

    # -----------------------------------------------------------------------
    # Multi-tenancy / Security Tests
    # -----------------------------------------------------------------------

    def test_cannot_access_other_organization_employees(self):
        other_user = User.objects.create_user(
            username="other_admin", email="other@example.com", password="Password123!"
        )
        other_org = Organization.objects.create(name="Other Corp", user=other_user)
        other_emp = Employee.objects.create(
            organization=other_org,
            name="Confidential Executive",
            basic_salary=Decimal("150000.00"),
        )

        res = self.client.get(f"/api/hrm/employees/{other_emp.id}/", **self.headers)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_missing_organization_header_is_rejected(self):
        res = self.client.get("/api/hrm/employees/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
