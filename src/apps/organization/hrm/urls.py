from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.organization.hrm.announcements import (
    StaffAnnouncementDeleteView,
    StaffAnnouncementListCreateView,
    StaffAnnouncementMarkReadView,
    StaffAnnouncementRespondView,
)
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
    path("announcements/", StaffAnnouncementListCreateView.as_view(), name="hrm-announcements"),
    path("announcements/<int:pk>/", StaffAnnouncementDeleteView.as_view(), name="hrm-announcement-delete"),
    path("announcements/<int:pk>/mark-read/", StaffAnnouncementMarkReadView.as_view(), name="hrm-announcement-read"),
    path("announcements/<int:pk>/respond/", StaffAnnouncementRespondView.as_view(), name="hrm-announcement-respond"),
    path("", include(router.urls)),
]
