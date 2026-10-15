from rest_framework.permissions import BasePermission
from rest_framework.throttling import UserRateThrottle

from apps.account.models import OrganizationMember, get_active_organization

HRM_ROLES = {"OWNER", "ADMIN", "EDITOR"}
HRM_ADMIN_ROLES = {"OWNER", "ADMIN"}


class HRMThrottle(UserRateThrottle):
    scope = "hrm"
    rate = "300/min"


class HRMPermission(BasePermission):
    """
    Organization-scoped RBAC for HRM.

    * The ``x-organization-id`` header is mandatory (fail closed).
    * Salary data is sensitive, so VIEWER members have no HRM access.
    * OWNER / ADMIN / EDITOR can read and edit.
    * Money-moving / destructive actions listed in ``view.admin_actions``
      (e.g. ``pay``, ``cancel``, ``destroy``) require OWNER or ADMIN.
    """

    message = "You do not have permission to access HR data for this organization."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False

        org = get_active_organization(user, request, require_header=True)
        if not org:
            self.message = "x-organization-id header is required."
            return False

        member = OrganizationMember.objects.filter(organization=org, user=user).first()
        if not member and (org.user_id == user.id or org.created_by_id == user.id):
            member, _ = OrganizationMember.objects.get_or_create(
                organization=org, user=user, defaults={"role": "OWNER"}
            )
        if not member or member.role not in HRM_ROLES:
            return False

        request.active_organization = org
        request.organization_member = member

        action = getattr(view, "action", None)
        if action and action in getattr(view, "admin_actions", ()):
            if member.role not in HRM_ADMIN_ROLES:
                self.message = "Only organization owners or admins can perform this action."
                return False
        return True

    def has_object_permission(self, request, view, obj):
        org = getattr(request, "active_organization", None)
        return bool(org and getattr(obj, "organization_id", None) == org.id)
