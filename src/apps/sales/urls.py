from django.urls import path, include
from rest_framework.routers import DefaultRouter
from apps.sales.utils.views import get_nepal_fiscal_year_api
from apps.sales.views import (
    SalesProductView,
    ProductView,
    ClientView,
    InvoiceAPIView,
    QuotationApiView,
    InvoicePaymentAPIView,
    SalesPurchaseChartViewSet,
    LedgerViewSet,
    salesCount,
    CreditNoteAPIView,
    YtoClaimAPIView,
    ClientSupprtAPIView,
    TopClientsApiView,
    MonthlySalesDuesOverDues,
    MonthlyProductSales,
    PortfolioListCreateView,
    PortfolioSwitchView,
    PortfolioArchiveView,
    PortfolioSetPinView,
    PortfolioEmailUpdateView,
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
    path("clients/", ClientView.as_view()),
    path("clients/<int:pk>/", ClientView.as_view()),
    path("products/<int:pk>", ProductView.as_view()),
    path("invoice/", InvoiceAPIView.as_view()),
    path("quotation/", QuotationApiView.as_view()),
    path("total-sales-product-chart/", SalesProductView.as_view()),
    path("invoice/<int:pk>/", InvoiceAPIView.as_view()),
    path("payment/", InvoicePaymentAPIView.as_view()),
    path("fiscal-year/", get_nepal_fiscal_year_api),
    path("top-clients/", TopClientsApiView.as_view()),
    path("monthly-sales-dues-overdues/", MonthlySalesDuesOverDues.as_view()),
    # path("clients/", InvoicePaymentAPIView.as_view()),
    path("credit-note/", CreditNoteAPIView.as_view()),
    path("yto-claim/", YtoClaimAPIView.as_view()),
    path("client-support/", ClientSupprtAPIView.as_view()),
    path("portfolio/", PortfolioListCreateView.as_view()),
    path("portfolio/<int:pk>/switch/", PortfolioSwitchView.as_view()),
    path("portfolio/<int:pk>/archive/", PortfolioArchiveView.as_view()),
    path("portfolio/<int:pk>/delete/", PortfolioArchiveView.as_view()),
    path("portfolio/<int:pk>/set-pin/", PortfolioSetPinView.as_view()),
    path("portfolio/<int:pk>/email/", PortfolioEmailUpdateView.as_view()),

    path("organization/", PortfolioListCreateView.as_view()),
    path("organization/<int:pk>/", PortfolioListCreateView.as_view()),
    path("organization/<int:pk>/update/", PortfolioListCreateView.as_view()),
    path("organization/<int:pk>/switch/", PortfolioSwitchView.as_view()),
    path("organization/<int:pk>/archive/", PortfolioArchiveView.as_view()),
    path("organization/<int:pk>/delete/", PortfolioArchiveView.as_view()),
    path("organization/<int:pk>/set-pin/", PortfolioSetPinView.as_view()),
    path("organization/<int:pk>/email/", PortfolioEmailUpdateView.as_view()),
]
