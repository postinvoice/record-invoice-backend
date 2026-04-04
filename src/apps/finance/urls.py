from django.urls import path

# from rest_framework.routers import DefaultRouter
from apps.finance.views import PartyView

# router = DefaultRouter()

urlpatterns = [
    path("party/", PartyView.as_view()),
    path("party/<int:id>", PartyView.as_view()),
]
