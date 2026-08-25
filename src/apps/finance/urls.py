from django.urls import path
from apps.finance.views import (
    PartyView,
    LiabilityCategoryView,
    LiabilityView,
    LiabilityPaymentView,
    LiabilityInterestView,
)

urlpatterns = [
    # ── Party ──────────────────────────────────────────────────────────────
    path("party/", PartyView.as_view()),
    path("party/<int:id>", PartyView.as_view()),

    # ── Liability Categories ───────────────────────────────────────────────
    path("liability-categories/", LiabilityCategoryView.as_view()),
    path("liability-categories/<int:id>/", LiabilityCategoryView.as_view()),

    # ── Liabilities ────────────────────────────────────────────────────────
    path("liabilities/", LiabilityView.as_view()),
    path("liabilities/<int:id>/", LiabilityView.as_view()),

    # ── Liability Payments ─────────────────────────────────────────────────
    path("liabilities/<int:liability_id>/payments/", LiabilityPaymentView.as_view()),
    path(
        "liabilities/<int:liability_id>/payments/<int:payment_id>/",
        LiabilityPaymentView.as_view(),
    ),

    # ── Interest Breakdown ─────────────────────────────────────────────────
    path("liabilities/<int:liability_id>/interest/", LiabilityInterestView.as_view()),
]
