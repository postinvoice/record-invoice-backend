from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from apps.organization.sales.views import UnlockSessionView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/sales/", include("apps.organization.sales.urls")),
    path("api/unlock-session/", UnlockSessionView.as_view(), name="unlock-session"),
    path("api/account/", include("apps.account.urls")),
    path("api/auth/", include("apps.account.urls")),
    path("api/organizations/", include("apps.account.urls")),
    path("api/purchase/", include("apps.organization.purchase.urls")),
    path("api/expense/", include("apps.organization.expense.urls")),
    path("api/finance/", include("apps.organization.finance.urls")),
    path("api/orders/", include("apps.organization.order_management.urls")),
    path("api/hrm/", include("apps.organization.hrm.urls")),
    path("api/hrmsystem/", include("apps.organization.hrm.urls")),
    path("api/restaurant/", include("apps.organization.restaurant.urls")),
    path("api/family/", include("apps.family.urls")),
    path("api/friends/", include("apps.friends.urls")),
    path("api/tourism/", include("apps.tourism.urls")),
] + static(settings.IMAGE_URL, document_root=settings.IMAGE_ROOT)

# In production, you should not use the static() function to serve media files. Instead, you should use a web server such as Nginx or Apache to serve static and media files.
