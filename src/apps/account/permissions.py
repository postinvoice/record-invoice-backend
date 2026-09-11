from rest_framework.permissions import BasePermission, SAFE_METHODS
from apps.account.models import OrganizationMember, get_active_organization


class HasOrganizationPermission(BasePermission):
    """
    Enforces Organization RBAC:
    - User must be authenticated.
    - x-organization-id header is mandatory.
    - User must be an OrganizationMember of the active organization.
    - Safe methods (GET, HEAD, OPTIONS) allowed for OWNER, ADMIN, EDITOR, VIEWER.
    - Mutating methods (POST, PUT, PATCH, DELETE) allowed for OWNER, ADMIN, and EDITOR.
    - VIEWER has read-only access.
    """
    message = "x-organization-id header is required for CRUD operations."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        active_org = get_active_organization(request.user, request, require_header=True)
        if not active_org:
            return False

        member = OrganizationMember.objects.filter(
            organization=active_org, user=request.user
        ).first()

        # Fallback for legacy owner organization
        if not member and (active_org.user_id == request.user.id or active_org.created_by_id == request.user.id):
            member, _ = OrganizationMember.objects.get_or_create(
                organization=active_org, user=request.user, defaults={"role": "OWNER"}
            )

        if not member:
            return False

        request.organization_member = member
        request.active_organization = active_org

        if request.method in SAFE_METHODS:
            return True

        return member.role in ["OWNER", "ADMIN", "EDITOR"]

    def has_object_permission(self, request, view, obj):
        active_org = getattr(request, "active_organization", None) or get_active_organization(
            request.user, request, require_header=True
        )
        if not active_org:
            return False

        obj_org = getattr(obj, "organization", None) or getattr(obj, "port", None)
        if obj_org and obj_org.id != active_org.id:
            return False

        member = getattr(request, "organization_member", None)
        if not member:
            member = OrganizationMember.objects.filter(
                organization=active_org, user=request.user
            ).first()

        if not member:
            return False

        if request.method in SAFE_METHODS:
            return True

        return member.role in ["OWNER", "ADMIN", "EDITOR"]


class IsOrgAdminOrOwner(BasePermission):
    """
    Allows access only to Organization Owners or Admins.
    """
    message = "x-organization-id header is required and user must be Org Admin/Owner."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        active_org = get_active_organization(request.user, request, require_header=True)
        if not active_org:
            return False

        member = OrganizationMember.objects.filter(
            organization=active_org, user=request.user
        ).first()

        if not member and (active_org.user_id == request.user.id or active_org.created_by_id == request.user.id):
            member, _ = OrganizationMember.objects.get_or_create(
                organization=active_org, user=request.user, defaults={"role": "OWNER"}
            )

        return bool(member and member.role in ["OWNER", "ADMIN"])


class IsOrgOwner(BasePermission):
    """
    Allows access only to the Organization Owner (creator/OWNER role).
    Used for destructive operations like deleting an organization.
    """
    message = "Only the organization owner can perform this action."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        active_org = get_active_organization(request.user, request, require_header=False)
        if not active_org:
            return False

        member = OrganizationMember.objects.filter(
            organization=active_org, user=request.user
        ).first()

        if not member and (active_org.user_id == request.user.id or active_org.created_by_id == request.user.id):
            member, _ = OrganizationMember.objects.get_or_create(
                organization=active_org, user=request.user, defaults={"role": "OWNER"}
            )

        return bool(member and member.role == "OWNER")


