from django.urls import path
from apps.organization.order_management.views import (
    OrderListCreateView,
    OrderDetailView,
    OrderStatusUpdateView,
    OrderItemView,
    ProductCatalogueView,
    OrderSummaryView,
)

urlpatterns = [
    # ── Product catalogue (for dropdown population) ──────────────────────
    path("products/", ProductCatalogueView.as_view(), name="order-product-catalogue"),

    # ── Dashboard summary ────────────────────────────────────────────────
    path("summary/", OrderSummaryView.as_view(), name="order-summary"),

    # ── Orders ───────────────────────────────────────────────────────────
    path("", OrderListCreateView.as_view(), name="order-list-create"),
    path("<int:pk>/", OrderDetailView.as_view(), name="order-detail"),
    path("<int:pk>/status/", OrderStatusUpdateView.as_view(), name="order-status-update"),

    # ── Order Items ───────────────────────────────────────────────────────
    path("<int:order_pk>/items/", OrderItemView.as_view(), name="order-item-list-create"),
    path(
        "<int:order_pk>/items/<int:item_pk>/",
        OrderItemView.as_view(),
        name="order-item-detail",
    ),
]
