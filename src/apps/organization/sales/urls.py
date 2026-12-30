from django.urls import path, include
from rest_framework.routers import DefaultRouter
from apps.organization.sales.utils.views import get_nepal_fiscal_year_api
from apps.organization.sales.views import (
    SalesProductView,
    ProductView,
    ProductQRView,
    ProductQRRequestOtpView,
    PublicProductQRDetailView,
    ClientView,
    InvoiceAPIView,
    QuotationApiView,
    PublicQuotationPdfView,
    InvoicePaymentAPIView,
    SalesPurchaseChartViewSet,
    LedgerViewSet,
    salesCount,
    CreditNoteAPIView,
    CreditNoteDetailAPIView,
    YtoClaimAPIView,
    ClientSupprtAPIView,
    TopClientsApiView,
    MonthlySalesDuesOverDues,
    MonthlyProductSales,
    InvoiceStatusSummaryView,
    RecentPaymentsView,
    OrganizationListCreateView,
    OrganizationSwitchView,
    OrganizationArchiveView,
    OrganizationSetPinView,
    OrganizationEmailUpdateView,
    ClientReportAPIView,
    WarehouseStallView,
    WarehouseStallQRRequestOtpView,
    WarehouseStallQRRegenerateView,
    WarehouseStallByQRView,
    InventoryEventsPingView,
    InventorySummaryView,
    InventoryScanView,
    InventoryMovementsView,
)

router = DefaultRouter()

router.register(r"graph", SalesPurchaseChartViewSet, basename="graph")
router.register(r"ledger", LedgerViewSet, basename="ledger")
router.register(r"counts", salesCount, basename="counts")
router.register(
    r"monthly-product-sales", MonthlyProductSales, basename="monthly_product_sales"
)

urlpatterns = [
    path("", include(router.urls)),
    path("products/", ProductView.as_view()),
    path("products/<int:pk>/", ProductView.as_view()),
    path("products/<int:pk>/qr/", ProductQRView.as_view(), name="product-qr"),
    path(
        "products/<int:pk>/qr/request-otp/",
        ProductQRRequestOtpView.as_view(),
        name="product-qr-request-otp",
    ),
    path(
        "public/product-qr/<str:qr_token>/",
        PublicProductQRDetailView.as_view(),
        name="public-product-qr",
    ),
    path("clients/", ClientView.as_view()),
    path("clients/<int:pk>/", ClientView.as_view()),
    path("products/<int:pk>", ProductView.as_view()),
    path("invoice/", InvoiceAPIView.as_view()),
    path("quotation/", QuotationApiView.as_view()),
    path("public/quotation/pdf/", PublicQuotationPdfView.as_view(), name="public-quotation-pdf"),
    path("total-sales-product-chart/", SalesProductView.as_view()),
    path("invoice-status-summary/", InvoiceStatusSummaryView.as_view()),
    path("recent-payments/", RecentPaymentsView.as_view()),
    path("invoice/<int:pk>/", InvoiceAPIView.as_view()),
    path("payment/", InvoicePaymentAPIView.as_view()),
    path("payment/<int:pk>/", InvoicePaymentAPIView.as_view()),
    path("fiscal-year/", get_nepal_fiscal_year_api),
    path("top-clients/", TopClientsApiView.as_view()),
    path("monthly-sales-dues-overdues/", MonthlySalesDuesOverDues.as_view()),
    path("client-report/", ClientReportAPIView.as_view(), name="client-report"),
    # path("clients/", InvoicePaymentAPIView.as_view()),
    path("credit-note/", CreditNoteAPIView.as_view()),
    path("credit-note/<int:pk>/", CreditNoteDetailAPIView.as_view()),
    path("yto-claim/", YtoClaimAPIView.as_view()),
    path("client-support/", ClientSupprtAPIView.as_view()),

    path("organization/", OrganizationListCreateView.as_view()),
    path("organization/<int:pk>/", OrganizationListCreateView.as_view()),
    path("organization/<int:pk>/update/", OrganizationListCreateView.as_view()),
    path("organization/<int:pk>/switch/", OrganizationSwitchView.as_view()),
    path("portfolio/<int:pk>/switch/", OrganizationSwitchView.as_view()),
    path("organization/<int:pk>/archive/", OrganizationArchiveView.as_view()),
    path("organization/<int:pk>/delete/", OrganizationArchiveView.as_view()),
    path("organization/<int:pk>/set-pin/", OrganizationSetPinView.as_view()),
    path("organization/<int:pk>/email/", OrganizationEmailUpdateView.as_view()),

    # Warehouse & Stall QR Inventory Tracking
    path("inventory/summary/", InventorySummaryView.as_view(), name="inventory-summary"),
    path("inventory/stalls/", WarehouseStallView.as_view(), name="inventory-stalls"),
    path(
        "inventory/stalls/by-qr/",
        WarehouseStallByQRView.as_view(),
        name="inventory-stall-by-qr",
    ),
    path(
        "inventory/events/ping/",
        InventoryEventsPingView.as_view(),
        name="inventory-events-ping",
    ),
    path("inventory/stalls/<int:pk>/", WarehouseStallView.as_view(), name="inventory-stall-detail"),
    path(
        "inventory/stalls/<int:pk>/qr/request-otp/",
        WarehouseStallQRRequestOtpView.as_view(),
        name="inventory-stall-qr-request-otp",
    ),
    path(
        "inventory/stalls/<int:pk>/qr/regenerate/",
        WarehouseStallQRRegenerateView.as_view(),
        name="inventory-stall-qr-regenerate",
    ),
    path("inventory/scan/", InventoryScanView.as_view(), name="inventory-scan"),
    path("inventory/movements/", InventoryMovementsView.as_view(), name="inventory-movements"),
]
