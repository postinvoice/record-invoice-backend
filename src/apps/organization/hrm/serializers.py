from django.db import transaction
from rest_framework import serializers

from apps.organization.hrm import services
from apps.organization.hrm.models import (
    Department,
    Employee,
    EmployeeDocument,
    EmployeeRole,
    PaymentMethod,
    PaymentStatus,
    Payroll,
    ServicePayment,
    ServiceProvider,
    ServiceVehicle,
)


def _org(serializer):
    request = serializer.context.get("request")
    return getattr(request, "active_organization", None)


class OrgScopedPKField(serializers.PrimaryKeyRelatedField):
    """PK field whose queryset is limited to the request's active organization."""

    def get_queryset(self):
        org = _org(self.parent) if self.parent is not None else None
        qs = super().get_queryset()
        if org is None:
            return qs.none()
        return qs.filter(organization=org)


class UniqueNamePerOrgMixin:
    def validate_name(self, value):
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("Name is required.")
        org = _org(self)
        qs = self.Meta.model.objects.filter(organization=org, name__iexact=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("This name already exists.")
        return value


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------


class DepartmentSerializer(UniqueNamePerOrgMixin, serializers.ModelSerializer):
    employee_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Department
        fields = ["id", "name", "description", "is_active", "employee_count", "created_at"]
        read_only_fields = ["id", "created_at"]


class EmployeeRoleSerializer(UniqueNamePerOrgMixin, serializers.ModelSerializer):
    employee_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = EmployeeRole
        fields = ["id", "name", "description", "is_active", "employee_count", "created_at"]
        read_only_fields = ["id", "created_at"]


# ---------------------------------------------------------------------------
# Employee
# ---------------------------------------------------------------------------


class EmployeeDocumentSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(required=False)
    document_type_display = serializers.CharField(source="get_document_type_display", read_only=True)

    class Meta:
        model = EmployeeDocument
        fields = [
            "id",
            "document_type",
            "document_type_display",
            "document_number",
            "issued_by",
            "issued_date",
            "expiry_date",
            "notes",
        ]

    def validate(self, attrs):
        issued, expiry = attrs.get("issued_date"), attrs.get("expiry_date")
        if issued and expiry and expiry < issued:
            raise serializers.ValidationError({"expiry_date": "Expiry date must be after issue date."})
        return attrs


class EmployeeSerializer(serializers.ModelSerializer):
    department = OrgScopedPKField(queryset=Department.objects.all(), required=False, allow_null=True)
    role = OrgScopedPKField(queryset=EmployeeRole.objects.all(), required=False, allow_null=True)
    department_name = serializers.CharField(source="department.name", read_only=True, default=None)
    role_name = serializers.CharField(source="role.name", read_only=True, default=None)
    employment_type_display = serializers.CharField(
        source="get_employment_type_display", read_only=True
    )
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    pay_type_display = serializers.CharField(source="get_pay_type_display", read_only=True)
    documents = EmployeeDocumentSerializer(many=True, required=False)

    class Meta:
        model = Employee
        exclude = ["organization", "created_by", "user"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_name(self, value):
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("Name is required.")
        return value

    def validate_employee_code(self, value):
        value = (value or "").strip()
        if value:
            qs = Employee.objects.filter(organization=_org(self), employee_code__iexact=value)
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError("Employee code already in use.")
        return value

    def validate(self, attrs):
        joined = attrs.get("joined_date", getattr(self.instance, "joined_date", None))
        left = attrs.get("left_date", getattr(self.instance, "left_date", None))
        if joined and left and left < joined:
            raise serializers.ValidationError({"left_date": "Left date must be after joined date."})
        return attrs

    def _sync_documents(self, employee, documents):
        existing = {d.id: d for d in employee.documents.all()}
        keep_ids = set()
        for doc in documents:
            doc = dict(doc)
            doc_id = doc.pop("id", None)
            if doc_id and doc_id in existing:
                obj = existing[doc_id]
                for key, val in doc.items():
                    setattr(obj, key, val)
                obj.save()
                keep_ids.add(doc_id)
            else:
                obj = EmployeeDocument.objects.create(employee=employee, **doc)
                keep_ids.add(obj.id)
        employee.documents.exclude(id__in=keep_ids).delete()

    @transaction.atomic
    def create(self, validated_data):
        documents = validated_data.pop("documents", [])
        employee = super().create(validated_data)
        self._sync_documents(employee, documents)
        return employee

    @transaction.atomic
    def update(self, instance, validated_data):
        documents = validated_data.pop("documents", None)
        employee = super().update(instance, validated_data)
        if documents is not None:
            self._sync_documents(employee, documents)
        return employee


class EmployeeListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for list views (no documents / bank details)."""

    department_name = serializers.CharField(source="department.name", read_only=True, default=None)
    role_name = serializers.CharField(source="role.name", read_only=True, default=None)
    employment_type_display = serializers.CharField(
        source="get_employment_type_display", read_only=True
    )
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    document_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Employee
        fields = [
            "id",
            "name",
            "employee_code",
            "email",
            "phone",
            "department",
            "department_name",
            "role",
            "role_name",
            "employment_type",
            "employment_type_display",
            "status",
            "status_display",
            "pay_type",
            "basic_salary",
            "allowance",
            "daily_rate",
            "hourly_rate",
            "pf_enabled",
            "cit_enabled",
            "ssf_enabled",
            "joined_date",
            "document_count",
        ]


# ---------------------------------------------------------------------------
# Payroll
# ---------------------------------------------------------------------------

PAYROLL_INPUT_FIELDS = [
    "rate",
    "units_worked",
    "allowance",
    "overtime",
    "bonus",
    "other_earnings",
    "advance_deduction",
    "other_deductions",
]


class PayrollSerializer(serializers.ModelSerializer):
    employee = OrgScopedPKField(queryset=Employee.objects.all())
    employee_name = serializers.CharField(source="employee.name", read_only=True)
    employee_code = serializers.CharField(source="employee.employee_code", read_only=True)
    employment_type = serializers.CharField(source="employee.employment_type", read_only=True)
    role_name = serializers.CharField(source="employee.role.name", read_only=True, default=None)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    tax_override = serializers.DecimalField(
        max_digits=14, decimal_places=2, write_only=True, required=False, allow_null=True,
        min_value=0,
    )
    # Inputs that are optional (computed defaults are used when omitted)
    rate = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True, min_value=0)
    allowance = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True, min_value=0)
    units_worked = serializers.DecimalField(max_digits=8, decimal_places=2, required=False, min_value=0)
    overtime = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, min_value=0)
    bonus = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, min_value=0)
    other_earnings = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, min_value=0)
    advance_deduction = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, min_value=0)
    other_deductions = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, min_value=0)

    class Meta:
        model = Payroll
        fields = [
            "id",
            "employee",
            "employee_name",
            "employee_code",
            "employment_type",
            "role_name",
            "period_start",
            "period_end",
            "period_label",
            "pay_type",
            "rate",
            "units_worked",
            "basic_amount",
            "allowance",
            "overtime",
            "bonus",
            "other_earnings",
            "gross_pay",
            "pf_employee",
            "cit",
            "ssf_employee",
            "tax",
            "tax_override",
            "advance_deduction",
            "other_deductions",
            "total_deductions",
            "pf_employer",
            "ssf_employer",
            "net_pay",
            "total_cost",
            "status",
            "status_display",
            "payment_date",
            "payment_method",
            "expense",
            "remarks",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "period_label",
            "pay_type",
            "basic_amount",
            "gross_pay",
            "pf_employee",
            "cit",
            "ssf_employee",
            "tax",
            "total_deductions",
            "pf_employer",
            "ssf_employer",
            "net_pay",
            "total_cost",
            "status",
            "payment_date",
            "payment_method",
            "expense",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        instance = self.instance
        if instance is not None and instance.status != PaymentStatus.DRAFT:
            raise serializers.ValidationError("Only draft payrolls can be edited.")

        employee = attrs.get("employee", getattr(instance, "employee", None))
        start = attrs.get("period_start", getattr(instance, "period_start", None))
        end = attrs.get("period_end", getattr(instance, "period_end", None))
        if start and end and end < start:
            raise serializers.ValidationError({"period_end": "Period end must be on/after start."})

        if employee and start and end:
            clash = Payroll.objects.filter(
                employee=employee, period_start=start, period_end=end
            ).exclude(status=PaymentStatus.CANCELLED)
            if instance is not None:
                clash = clash.exclude(pk=instance.pk)
            if clash.exists():
                raise serializers.ValidationError(
                    "A payroll already exists for this employee and period."
                )
        return attrs

    def _compute(self, employee, attrs, instance=None):
        inputs = {}
        for field in PAYROLL_INPUT_FIELDS:
            if field in attrs:
                inputs[field] = attrs[field]
            elif instance is not None:
                inputs[field] = getattr(instance, field)
        inputs["tax_override"] = attrs.get("tax_override")
        result = services.compute_payroll(employee, inputs)
        if result["net_pay"] < 0:
            raise serializers.ValidationError("Deductions exceed gross pay; net pay cannot be negative.")
        return result

    def create(self, validated_data):
        validated_data.pop("tax_override", None)
        employee = validated_data["employee"]
        computed = self._compute(employee, self.initial_validated(validated_data))
        validated_data.update(computed)
        validated_data["period_label"] = services.build_period_label(
            validated_data["period_start"], validated_data["period_end"]
        )
        return super().create(validated_data)

    def update(self, instance, validated_data):
        attrs = self.initial_validated(validated_data)
        validated_data.pop("tax_override", None)
        employee = validated_data.get("employee", instance.employee)
        computed = self._compute(employee, attrs, instance=instance)
        validated_data.update(computed)
        start = validated_data.get("period_start", instance.period_start)
        end = validated_data.get("period_end", instance.period_end)
        validated_data["period_label"] = services.build_period_label(start, end)
        return super().update(instance, validated_data)

    def initial_validated(self, validated_data):
        attrs = dict(validated_data)
        if "tax_override" in self.validated_data:
            attrs["tax_override"] = self.validated_data["tax_override"]
        return attrs


class PayrollPreviewSerializer(serializers.Serializer):
    employee = serializers.IntegerField()
    period_start = serializers.DateField(required=False)
    period_end = serializers.DateField(required=False)
    rate = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True, min_value=0)
    units_worked = serializers.DecimalField(max_digits=8, decimal_places=2, required=False, min_value=0)
    allowance = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True, min_value=0)
    overtime = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, min_value=0)
    bonus = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, min_value=0)
    other_earnings = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, min_value=0)
    advance_deduction = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, min_value=0)
    other_deductions = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, min_value=0)
    tax_override = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True, min_value=0)


class PayrollGenerateSerializer(serializers.Serializer):
    period_start = serializers.DateField()
    period_end = serializers.DateField()
    employee_ids = serializers.ListField(child=serializers.IntegerField(), required=False)
    include_part_time = serializers.BooleanField(default=True)

    def validate(self, attrs):
        if attrs["period_end"] < attrs["period_start"]:
            raise serializers.ValidationError({"period_end": "Period end must be on/after start."})
        return attrs


class MarkPaidSerializer(serializers.Serializer):
    payment_date = serializers.DateField()
    payment_method = serializers.ChoiceField(choices=PaymentMethod.choices, required=False, allow_blank=True)


# ---------------------------------------------------------------------------
# Services (vehicles / drivers)
# ---------------------------------------------------------------------------


class ServiceVehicleSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(required=False)
    vehicle_type_display = serializers.CharField(source="get_vehicle_type_display", read_only=True)

    class Meta:
        model = ServiceVehicle
        exclude = ["provider"]


class ServiceProviderSerializer(serializers.ModelSerializer):
    vehicles = ServiceVehicleSerializer(many=True, required=False)
    service_type_display = serializers.CharField(source="get_service_type_display", read_only=True)
    rate_type_display = serializers.CharField(source="get_rate_type_display", read_only=True)
    total_paid = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True, default=0)

    class Meta:
        model = ServiceProvider
        exclude = ["organization", "created_by"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_name(self, value):
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("Name is required.")
        return value

    def validate(self, attrs):
        start = attrs.get("contract_start", getattr(self.instance, "contract_start", None))
        end = attrs.get("contract_end", getattr(self.instance, "contract_end", None))
        if start and end and end < start:
            raise serializers.ValidationError({"contract_end": "Contract end must be after start."})
        return attrs

    def _sync_vehicles(self, provider, vehicles):
        existing = {v.id: v for v in provider.vehicles.all()}
        keep_ids = set()
        for vehicle in vehicles:
            vehicle = dict(vehicle)
            vid = vehicle.pop("id", None)
            if vid and vid in existing:
                obj = existing[vid]
                for key, val in vehicle.items():
                    setattr(obj, key, val)
                obj.save()
                keep_ids.add(vid)
            else:
                obj = ServiceVehicle.objects.create(provider=provider, **vehicle)
                keep_ids.add(obj.id)
        removed = provider.vehicles.exclude(id__in=keep_ids)
        # Keep vehicles referenced by payments (history) but deactivate them.
        removed.filter(payments__isnull=False).update(is_active=False)
        removed.filter(payments__isnull=True).delete()

    @transaction.atomic
    def create(self, validated_data):
        vehicles = validated_data.pop("vehicles", [])
        provider = super().create(validated_data)
        self._sync_vehicles(provider, vehicles)
        return provider

    @transaction.atomic
    def update(self, instance, validated_data):
        vehicles = validated_data.pop("vehicles", None)
        provider = super().update(instance, validated_data)
        if vehicles is not None:
            self._sync_vehicles(provider, vehicles)
        return provider


class ServicePaymentSerializer(serializers.ModelSerializer):
    provider = OrgScopedPKField(queryset=ServiceProvider.objects.all())
    vehicle = serializers.PrimaryKeyRelatedField(
        queryset=ServiceVehicle.objects.all(), required=False, allow_null=True
    )
    provider_name = serializers.CharField(source="provider.name", read_only=True)
    vehicle_label = serializers.SerializerMethodField()
    rate_type_display = serializers.CharField(source="get_rate_type_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    rate = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True, min_value=0)
    tds_rate = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, allow_null=True, min_value=0, max_value=100)
    rate_type = serializers.CharField(required=False, allow_blank=True)

    class Meta:
        model = ServicePayment
        exclude = ["organization", "created_by"]
        read_only_fields = [
            "id",
            "base_amount",
            "gross_amount",
            "tds_amount",
            "net_amount",
            "status",
            "payment_date",
            "payment_method",
            "expense",
            "created_at",
            "updated_at",
        ]

    def get_vehicle_label(self, obj):
        v = obj.vehicle
        if not v:
            return None
        parts = [p for p in [v.vehicle_number, v.driver_name] if p]
        return " · ".join(parts) or str(v)

    def validate_rate_type(self, value):
        from apps.organization.hrm.models import RateType

        if value and value not in RateType.values:
            raise serializers.ValidationError("Invalid rate type.")
        return value

    def validate(self, attrs):
        instance = self.instance
        if instance is not None and instance.status != PaymentStatus.DRAFT:
            raise serializers.ValidationError("Only draft payments can be edited.")
        provider = attrs.get("provider", getattr(instance, "provider", None))
        vehicle = attrs.get("vehicle", getattr(instance, "vehicle", None))
        if vehicle and provider and vehicle.provider_id != provider.id:
            raise serializers.ValidationError({"vehicle": "Vehicle does not belong to this provider."})
        start = attrs.get("period_start", getattr(instance, "period_start", None))
        end = attrs.get("period_end", getattr(instance, "period_end", None))
        if start and end and end < start:
            raise serializers.ValidationError({"period_end": "Period end must be on/after start."})
        return attrs

    def _apply_computation(self, validated_data, instance=None):
        provider = validated_data.get("provider") or instance.provider

        def pick(field, default):
            if validated_data.get(field) not in (None, ""):
                return validated_data[field]
            if instance is not None and field not in validated_data:
                return getattr(instance, field)
            return default

        inputs = {
            "rate_type": pick("rate_type", provider.rate_type),
            "rate": pick("rate", provider.rate),
            "quantity": pick("quantity", 1),
            "extra_charges": pick("extra_charges", 0),
            "deductions": pick("deductions", 0),
            "tds_rate": pick("tds_rate", provider.tds_rate),
        }
        computed = services.compute_service_payment(inputs)
        if computed["net_amount"] < 0:
            raise serializers.ValidationError("Deductions exceed the payable amount.")
        validated_data.update(computed)
        return validated_data

    def create(self, validated_data):
        return super().create(self._apply_computation(validated_data))

    def update(self, instance, validated_data):
        return super().update(instance, self._apply_computation(validated_data, instance))
