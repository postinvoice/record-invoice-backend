from django.urls import path

from apps.invoice_scanner.views import ScanFallbackView

app_name = "invoice_scanner"

urlpatterns = [
    path("scan/", ScanFallbackView.as_view(), name="scan-fallback"),
]