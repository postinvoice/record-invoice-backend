from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.organization.hrm.views import (
    DepartmentViewSet,
    EmployeeRoleViewSet,
    EmployeeViewSet,
    HRMDashboardStatsView,
    PayrollViewSet,
    ServicePaymentViewSet,
    ServiceProviderViewSet,
)

router = DefaultRouter()
router.register(r"departments", DepartmentViewSet, basename="hrm-departments")
router.register(r"roles", EmployeeRoleViewSet, basename="hrm-roles")
router.register(r"employees", EmployeeViewSet, basename="hrm-employees")
router.register(r"payrolls", PayrollViewSet, basename="hrm-payrolls")
router.register(r"service-providers", ServiceProviderViewSet, basename="hrm-service-providers")
router.register(r"service-payments", ServicePaymentViewSet, basename="hrm-service-payments")

urlpatterns = [
    path("stats/", HRMDashboardStatsView.as_view(), name="hrm-stats"),
    path("", include(router.urls)),
]
