from django.contrib import admin
from apps.organization.hrm.models import (
    Department,
    Employee,
    EmployeeDocument,
    EmployeeRole,
    Payroll,
    ServiceProvider,
    ServiceVehicle,
    ServicePayment,
)


class EmployeeDocumentInline(admin.TabularInline):
    model = EmployeeDocument
    extra = 0


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ("name", "employee_code", "organization", "employment_type", "status", "role", "basic_salary")
    list_filter = ("status", "employment_type", "organization")
    search_fields = ("name", "employee_code", "email", "phone")
    inlines = [EmployeeDocumentInline]


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "organization", "is_active")
    list_filter = ("organization", "is_active")
    search_fields = ("name",)


@admin.register(EmployeeRole)
class EmployeeRoleAdmin(admin.ModelAdmin):
    list_display = ("name", "organization", "is_active")
    list_filter = ("organization", "is_active")
    search_fields = ("name",)


@admin.register(Payroll)
class PayrollAdmin(admin.ModelAdmin):
    list_display = ("employee", "organization", "period_label", "gross_pay", "total_deductions", "net_pay", "status", "payment_date")
    list_filter = ("status", "organization")
    search_fields = ("employee__name", "period_label")


class ServiceVehicleInline(admin.TabularInline):
    model = ServiceVehicle
    extra = 0


@admin.register(ServiceProvider)
class ServiceProviderAdmin(admin.ModelAdmin):
    list_display = ("name", "organization", "service_type", "rate_type", "rate", "is_active")
    list_filter = ("service_type", "rate_type", "organization", "is_active")
    search_fields = ("name", "contact_person", "phone")
    inlines = [ServiceVehicleInline]


@admin.register(ServiceVehicle)
class ServiceVehicleAdmin(admin.ModelAdmin):
    list_display = ("vehicle_number", "provider", "vehicle_type", "driver_name", "driver_phone", "is_active")
    list_filter = ("vehicle_type", "is_active")
    search_fields = ("vehicle_number", "driver_name")


@admin.register(ServicePayment)
class ServicePaymentAdmin(admin.ModelAdmin):
    list_display = ("provider", "vehicle", "organization", "period_start", "gross_amount", "net_amount", "status", "payment_date")
    list_filter = ("status", "organization")
    search_fields = ("provider__name",)
