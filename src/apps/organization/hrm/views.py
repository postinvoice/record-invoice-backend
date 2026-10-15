from decimal import Decimal
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.account.models import get_active_organization
from apps.organization.hrm import services
from apps.organization.hrm.models import (
    Department,
    Employee,
    EmployeeRole,
    EmployeeStatus,
    EmploymentType,
    PaymentStatus,
    Payroll,
    ServicePayment,
    ServiceProvider,
    ServiceVehicle,
)
from apps.organization.hrm.permissions import HRMPermission
from apps.organization.hrm.serializers import (
    DepartmentSerializer,
    EmployeeListSerializer,
    EmployeeRoleSerializer,
    EmployeeSerializer,
    MarkPaidSerializer,
    PayrollGenerateSerializer,
    PayrollPreviewSerializer,
    PayrollSerializer,
    ServicePaymentSerializer,
    ServiceProviderSerializer,
)


class BaseHRMViewSet(viewsets.ModelViewSet):
    permission_classes = [HRMPermission]
    admin_actions = ("destroy",)

    def get_organization(self):
        return getattr(self.request, "active_organization", None) or get_active_organization(
            self.request.user, self.request, require_header=True
        )

    def perform_create(self, serializer):
        serializer.save(
            organization=self.get_organization(),
            created_by=self.request.user,
        )


# ---------------------------------------------------------------------------
# Department ViewSet
# ---------------------------------------------------------------------------


class DepartmentViewSet(BaseHRMViewSet):
    serializer_class = DepartmentSerializer

    def get_queryset(self):
        org = self.get_organization()
        if not org:
            return Department.objects.none()
        return Department.objects.filter(organization=org).annotate(
            employee_count=Count("employees", filter=Q(employees__status=EmployeeStatus.ACTIVE))
        )

    @action(detail=False, methods=["post"], url_path="seed-defaults")
    def seed_defaults(self, request):
        from apps.organization.hrm.services import seed_default_departments_and_roles

        org = self.get_organization()
        if not org:
            return Response(
                {"detail": "Organization context required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        depts, roles = seed_default_departments_and_roles(org, created_by=request.user)
        return Response(
            {
                "detail": "Standard departments and roles seeded successfully.",
                "departments_count": len(depts),
                "roles_count": len(roles),
            },
            status=status.HTTP_200_OK,
        )


# ---------------------------------------------------------------------------
# Role ViewSet
# ---------------------------------------------------------------------------


class EmployeeRoleViewSet(BaseHRMViewSet):
    serializer_class = EmployeeRoleSerializer

    def get_queryset(self):
        org = self.get_organization()
        if not org:
            return EmployeeRole.objects.none()
        return EmployeeRole.objects.filter(organization=org).annotate(
            employee_count=Count("employees", filter=Q(employees__status=EmployeeStatus.ACTIVE))
        )

    @action(detail=False, methods=["post"], url_path="seed-defaults")
    def seed_defaults(self, request):
        from apps.organization.hrm.services import seed_default_departments_and_roles

        org = self.get_organization()
        if not org:
            return Response(
                {"detail": "Organization context required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        depts, roles = seed_default_departments_and_roles(org, created_by=request.user)
        return Response(
            {
                "detail": "Standard departments and roles seeded successfully.",
                "departments_count": len(depts),
                "roles_count": len(roles),
            },
            status=status.HTTP_200_OK,
        )



# ---------------------------------------------------------------------------
# Employee ViewSet
# ---------------------------------------------------------------------------


class EmployeeViewSet(BaseHRMViewSet):
    def get_serializer_class(self):
        if self.action == "list":
            return EmployeeListSerializer
        return EmployeeSerializer

    def get_queryset(self):
        org = self.get_organization()
        if not org:
            return Employee.objects.none()

        qs = (
            Employee.objects.filter(organization=org)
            .select_related("department", "role")
            .prefetch_related("documents")
            .annotate(document_count=Count("documents"))
        )

        search = self.request.query_params.get("search")
        if search:
            search = search.strip()
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(employee_code__icontains=search)
                | Q(phone__icontains=search)
                | Q(email__icontains=search)
            )

        status_param = self.request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param.upper())

        emp_type = self.request.query_params.get("employment_type")
        if emp_type:
            qs = qs.filter(employment_type=emp_type.upper())

        dept_id = self.request.query_params.get("department")
        if dept_id:
            qs = qs.filter(department_id=dept_id)

        role_id = self.request.query_params.get("role")
        if role_id:
            qs = qs.filter(role_id=role_id)

        return qs.order_by("name")

    @action(detail=False, methods=["get"])
    def summary(self, request):
        org = self.get_organization()
        if not org:
            return Response({"error": "Active organization required"}, status=status.HTTP_400_BAD_REQUEST)

        emp_qs = Employee.objects.filter(organization=org)
        total = emp_qs.count()
        active = emp_qs.filter(status=EmployeeStatus.ACTIVE).count()
        part_time = emp_qs.filter(
            status=EmployeeStatus.ACTIVE, employment_type=EmploymentType.PART_TIME
        ).count()
        full_time = emp_qs.filter(
            status=EmployeeStatus.ACTIVE, employment_type=EmploymentType.FULL_TIME
        ).count()
        other_type = active - (part_time + full_time)

        monthly_est = (
            emp_qs.filter(status=EmployeeStatus.ACTIVE).aggregate(
                total_basic=Sum("basic_salary"), total_allowance=Sum("allowance")
            )
        )
        basic_sum = monthly_est["total_basic"] or Decimal("0.00")
        allowance_sum = monthly_est["total_allowance"] or Decimal("0.00")

        return Response(
            {
                "total_employees": total,
                "active_employees": active,
                "full_time_employees": full_time,
                "part_time_employees": part_time,
                "other_type_employees": other_type,
                "estimated_monthly_basic": basic_sum,
                "estimated_monthly_allowance": allowance_sum,
                "estimated_monthly_total": basic_sum + allowance_sum,
            }
        )


# ---------------------------------------------------------------------------
# Payroll ViewSet
# ---------------------------------------------------------------------------


class PayrollViewSet(BaseHRMViewSet):
    serializer_class = PayrollSerializer
    admin_actions = ("destroy", "pay", "cancel")

    def get_queryset(self):
        org = self.get_organization()
        if not org:
            return Payroll.objects.none()

        qs = Payroll.objects.filter(organization=org).select_related(
            "employee", "employee__role", "expense"
        )

        emp_id = self.request.query_params.get("employee")
        if emp_id:
            qs = qs.filter(employee_id=emp_id)

        status_param = self.request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param.upper())

        from_date = self.request.query_params.get("from_date")
        if from_date:
            qs = qs.filter(period_start__gte=from_date)

        to_date = self.request.query_params.get("to_date")
        if to_date:
            qs = qs.filter(period_end__lte=to_date)

        return qs.order_by("-period_start", "-id")

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.status != PaymentStatus.DRAFT:
            raise ValidationError("Only draft payrolls can be deleted. Cancel paid ones instead.")
        return super().destroy(request, *args, **kwargs)

    @action(detail=False, methods=["post"])
    def preview(self, request):
        serializer = PayrollPreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        org = self.get_organization()
        employee = Employee.objects.filter(organization=org, id=data["employee"]).first()
        if not employee:
            return Response({"error": "Employee not found"}, status=status.HTTP_404_NOT_FOUND)

        computed = services.compute_payroll(employee, data)
        return Response(computed, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"])
    def generate(self, request):
        serializer = PayrollGenerateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        org = self.get_organization()
        period_start = data["period_start"]
        period_end = data["period_end"]

        emp_qs = Employee.objects.filter(organization=org, status=EmployeeStatus.ACTIVE)
        if not data.get("include_part_time", True):
            emp_qs = emp_qs.exclude(employment_type=EmploymentType.PART_TIME)

        if data.get("employee_ids"):
            emp_qs = emp_qs.filter(id__in=data["employee_ids"])

        existing_payroll_emp_ids = set(
            Payroll.objects.filter(
                organization=org,
                period_start=period_start,
                period_end=period_end,
            )
            .exclude(status=PaymentStatus.CANCELLED)
            .values_list("employee_id", flat=True)
        )

        created_payrolls = []
        with transaction.atomic():
            for emp in emp_qs:
                if emp.id in existing_payroll_emp_ids:
                    continue

                computed = services.compute_payroll(emp, {})
                period_label = services.build_period_label(period_start, period_end)

                payroll = Payroll.objects.create(
                    organization=org,
                    created_by=request.user,
                    employee=emp,
                    period_start=period_start,
                    period_end=period_end,
                    period_label=period_label,
                    status=PaymentStatus.DRAFT,
                    **computed,
                )
                created_payrolls.append(payroll)

        return Response(
            {
                "message": f"Generated {len(created_payrolls)} draft payrolls.",
                "created_count": len(created_payrolls),
                "payrolls": PayrollSerializer(created_payrolls, many=True).data,
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        instance = self.get_object()
        serializer = MarkPaidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            paid_payroll = services.mark_payroll_paid(
                payroll=instance,
                user=request.user,
                payment_date=data["payment_date"],
                payment_method=data.get("payment_method", ""),
            )
        except ValueError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(PayrollSerializer(paid_payroll).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        instance = self.get_object()
        cancelled = services.cancel_payroll(instance)
        return Response(PayrollSerializer(cancelled).data, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Service Provider ViewSet
# ---------------------------------------------------------------------------


class ServiceProviderViewSet(BaseHRMViewSet):
    serializer_class = ServiceProviderSerializer

    def get_queryset(self):
        org = self.get_organization()
        if not org:
            return ServiceProvider.objects.none()

        qs = (
            ServiceProvider.objects.filter(organization=org)
            .prefetch_related("vehicles")
            .annotate(
                total_paid=Sum(
                    "payments__gross_amount",
                    filter=Q(payments__status=PaymentStatus.PAID),
                )
            )
        )

        search = self.request.query_params.get("search")
        if search:
            search = search.strip()
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(contact_person__icontains=search)
                | Q(phone__icontains=search)
                | Q(vehicles__vehicle_number__icontains=search)
                | Q(vehicles__driver_name__icontains=search)
            ).distinct()

        service_type = self.request.query_params.get("service_type")
        if service_type:
            qs = qs.filter(service_type=service_type.upper())

        is_active = self.request.query_params.get("is_active")
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() in ("true", "1"))

        return qs.order_by("name")


# ---------------------------------------------------------------------------
# Service Payment ViewSet
# ---------------------------------------------------------------------------


class ServicePaymentViewSet(BaseHRMViewSet):
    serializer_class = ServicePaymentSerializer
    admin_actions = ("destroy", "pay", "cancel")

    def get_queryset(self):
        org = self.get_organization()
        if not org:
            return ServicePayment.objects.none()

        qs = ServicePayment.objects.filter(organization=org).select_related(
            "provider", "vehicle", "expense"
        )

        provider_id = self.request.query_params.get("provider")
        if provider_id:
            qs = qs.filter(provider_id=provider_id)

        status_param = self.request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param.upper())

        from_date = self.request.query_params.get("from_date")
        if from_date:
            qs = qs.filter(period_start__gte=from_date)

        to_date = self.request.query_params.get("to_date")
        if to_date:
            qs = qs.filter(period_end__lte=to_date)

        return qs.order_by("-period_start", "-id")

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.status != PaymentStatus.DRAFT:
            raise ValidationError("Only draft service payments can be deleted. Cancel paid ones instead.")
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        instance = self.get_object()
        serializer = MarkPaidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            paid_payment = services.mark_service_payment_paid(
                payment=instance,
                user=request.user,
                payment_date=data["payment_date"],
                payment_method=data.get("payment_method", ""),
            )
        except ValueError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(ServicePaymentSerializer(paid_payment).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        instance = self.get_object()
        cancelled = services.cancel_service_payment(instance)
        return Response(ServicePaymentSerializer(cancelled).data, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Dashboard Stats View
# ---------------------------------------------------------------------------


class HRMDashboardStatsView(APIView):
    permission_classes = [HRMPermission]

    def get(self, request):
        org = getattr(request, "active_organization", None) or get_active_organization(
            request.user, request, require_header=True
        )
        if not org:
            return Response({"error": "Active organization required"}, status=status.HTTP_400_BAD_REQUEST)

        now = timezone.now().date()
        first_of_month = now.replace(day=1)

        emp_qs = Employee.objects.filter(organization=org)
        total_employees = emp_qs.count()
        active_employees = emp_qs.filter(status=EmployeeStatus.ACTIVE).count()
        part_time = emp_qs.filter(
            status=EmployeeStatus.ACTIVE, employment_type=EmploymentType.PART_TIME
        ).count()
        full_time = emp_qs.filter(
            status=EmployeeStatus.ACTIVE, employment_type=EmploymentType.FULL_TIME
        ).count()

        # Payroll stats
        payroll_qs = Payroll.objects.filter(organization=org)
        paid_this_month = (
            payroll_qs.filter(status=PaymentStatus.PAID, payment_date__gte=first_of_month).aggregate(
                total=Sum("total_cost")
            )["total"]
            or Decimal("0.00")
        )
        draft_payroll_count = payroll_qs.filter(status=PaymentStatus.DRAFT).count()

        # Service providers stats
        sp_qs = ServiceProvider.objects.filter(organization=org)
        active_providers = sp_qs.filter(is_active=True).count()
        active_vehicles = ServiceVehicle.objects.filter(
            provider__organization=org, is_active=True
        ).count()

        svc_payment_qs = ServicePayment.objects.filter(organization=org)
        svc_paid_this_month = (
            svc_payment_qs.filter(
                status=PaymentStatus.PAID, payment_date__gte=first_of_month
            ).aggregate(total=Sum("gross_amount"))["total"]
            or Decimal("0.00")
        )
        draft_svc_payment_count = svc_payment_qs.filter(status=PaymentStatus.DRAFT).count()

        return Response(
            {
                "total_employees": total_employees,
                "active_employees": active_employees,
                "full_time_employees": full_time,
                "part_time_employees": part_time,
                "paid_payroll_this_month": paid_this_month,
                "draft_payrolls": draft_payroll_count,
                "active_service_providers": active_providers,
                "active_service_vehicles": active_vehicles,
                "paid_services_this_month": svc_paid_this_month,
                "draft_service_payments": draft_svc_payment_count,
                "total_hrm_expense_this_month": paid_this_month + svc_paid_this_month,
            }
        )
