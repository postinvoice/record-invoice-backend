from django.urls import path
from apps.organization.purchase.views import ProductView, CategoryView, PurchaseView, SupplierView

urlpatterns = [
    path("product/", ProductView.as_view()),
    path("product/<int:pk>/", ProductView.as_view()),
    path("categories", CategoryView.as_view()),
    path("", PurchaseView.as_view()),
    path("<int:pk>/", PurchaseView.as_view()),
    path("purchase/", PurchaseView.as_view()),
    path("purchase/<int:pk>/", PurchaseView.as_view()),
    path("supplier/", SupplierView.as_view()),
    path("supplier/<int:pk>/", SupplierView.as_view()),
    path("po-products/", SupplierView.as_view()),
    # path('csi/', ClientSalesInformationView.as_view()),
]
