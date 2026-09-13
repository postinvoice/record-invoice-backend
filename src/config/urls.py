from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from apps.sales.views import UnlockSessionView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/sales/", include("apps.sales.urls")),
    path("api/unlock-session/", UnlockSessionView.as_view(), name="unlock-session"),
    path("api/account/", include("apps.account.urls")),
    path("api/auth/", include("apps.account.urls")),
    path("api/organizations/", include("apps.account.urls")),
    path("api/purchase/", include("apps.purchase.urls")),
    path("api/expense/", include("apps.expense.urls")),
    path("api/finance/", include("apps.finance.urls")),
    path("api/orders/", include("apps.order_management.urls")),
    path("api/family/", include("apps.family.urls")),
    path("api/friends/", include("apps.friends.urls")),
] + static(settings.IMAGE_URL, document_root=settings.IMAGE_ROOT)

# In production, you should not use the static() function to serve media files. Instead, you should use a web server such as Nginx or Apache to serve static and media files.
