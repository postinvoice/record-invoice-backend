from django.urls import path

from apps.organization.restaurant.views import (
    KitchenOrderStatusView,
    KitchenOrderView,
    MenuCategoryView,
    MenuItemView,
    PublicMenuItemClickView,
    PublicRequestBillView,
    PublicTableMenuView,
    PublicTableOrderView,
    PublicTableServiceRequestView,
    RestaurantDashboardView,
    RestaurantEventsPingView,
    RestaurantTableQrRegenerateView,
    RestaurantTableView,
    StaffServiceRequestView,
    TableCheckoutView,
    TableCloseSessionView,
    TableNewCustomerView,
    TableStatusUpdateView,
)

urlpatterns = [
    # Staff / Owner endpoints
    path("dashboard/", RestaurantDashboardView.as_view(), name="restaurant-dashboard"),
    path("events/ping/", RestaurantEventsPingView.as_view(), name="restaurant-events-ping"),
    path("tables/", RestaurantTableView.as_view(), name="restaurant-tables"),
    path("tables/<int:pk>/", RestaurantTableView.as_view(), name="restaurant-table-detail"),
    path(
        "tables/<int:pk>/regenerate-qr/",
        RestaurantTableQrRegenerateView.as_view(),
        name="restaurant-table-regenerate-qr",
    ),
    path(
        "tables/<int:pk>/checkout/",
        TableCheckoutView.as_view(),
        name="restaurant-table-checkout",
    ),
    path(
        "tables/<int:pk>/close-session/",
        TableCloseSessionView.as_view(),
        name="restaurant-table-close-session",
    ),
    path(
        "tables/<int:pk>/new-customer/",
        TableNewCustomerView.as_view(),
        name="restaurant-table-new-customer",
    ),
    path(
        "tables/<int:pk>/status/",
        TableStatusUpdateView.as_view(),
        name="restaurant-table-status",
    ),
    path("categories/", MenuCategoryView.as_view(), name="restaurant-categories"),
    path("categories/<int:pk>/", MenuCategoryView.as_view(), name="restaurant-category-detail"),
    path("menu-items/", MenuItemView.as_view(), name="restaurant-menu-items"),
    path("menu-items/<int:pk>/", MenuItemView.as_view(), name="restaurant-menu-item-detail"),
    path("orders/", KitchenOrderView.as_view(), name="restaurant-orders"),
    path("orders/<int:pk>/status/", KitchenOrderStatusView.as_view(), name="restaurant-order-status"),
    path("service-requests/", StaffServiceRequestView.as_view(), name="restaurant-service-requests"),
    path(
        "service-requests/<int:pk>/",
        StaffServiceRequestView.as_view(),
        name="restaurant-service-request-detail",
    ),
    # Public customer QR ordering endpoints
    path("public/table/<str:qr_token>/", PublicTableMenuView.as_view(), name="restaurant-public-menu"),
    path(
        "public/table/<str:qr_token>/order/",
        PublicTableOrderView.as_view(),
        name="restaurant-public-order",
    ),
    path(
        "public/table/<str:qr_token>/request-bill/",
        PublicRequestBillView.as_view(),
        name="restaurant-public-request-bill",
    ),
    path(
        "public/table/<str:qr_token>/service-request/",
        PublicTableServiceRequestView.as_view(),
        name="restaurant-public-service-request",
    ),
    path(
        "public/table/<str:qr_token>/item/<int:item_id>/click/",
        PublicMenuItemClickView.as_view(),
        name="restaurant-public-item-click",
    ),
]
