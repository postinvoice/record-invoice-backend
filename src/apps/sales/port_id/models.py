# Historical compatibility shim — kept for any third-party consumers.
# All internal code now imports Organization / get_active_organization directly.
# The underlying DB table was renamed from "account_data"."user_protfolio"
# to "account_data"."organization" via migration account.0013.

from apps.account.models import Organization, get_active_organization

__all__ = ["Organization", "get_active_organization"]
