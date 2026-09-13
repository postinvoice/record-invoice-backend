from django.apps import AppConfig


class InvoiceScannerConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.invoice_scanner"
    verbose_name = "Invoice Scanner"