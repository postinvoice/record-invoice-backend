from django.urls import path
from apps.organization.finance.views import (
    PartyView,
    LiabilityCategoryView,
    LiabilityView,
    LiabilityPaymentView,
    LiabilityInterestView,
    AssetCategoryView,
    FixedAssetView,
    FixedAssetDetailView,
    FixedAssetDepreciationView,
    FixedAssetSummaryView,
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

    # ── Fixed Asset Categories ─────────────────────────────────────────────
    path("asset-categories/", AssetCategoryView.as_view()),
    path("asset-categories/<int:id>/", AssetCategoryView.as_view()),

    # ── Fixed Assets ───────────────────────────────────────────────────────
    path("assets/", FixedAssetView.as_view()),
    path("assets/<int:id>/", FixedAssetDetailView.as_view()),
    path("assets/summary/", FixedAssetSummaryView.as_view()),

    # ── Asset Depreciation Logs ────────────────────────────────────────────
    path("assets/<int:asset_id>/depreciations/", FixedAssetDepreciationView.as_view()),
    path("assets/<int:asset_id>/depreciations/<int:dep_id>/", FixedAssetDepreciationView.as_view()),
]

