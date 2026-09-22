from django.urls import path
from apps.family.views import (
    FamilyView,
    FamilyMemberView,
    FamilyTransactionView,
    FamilyInvestmentView,
    FamilyBudgetView,
    FamilySummaryView,
    FamilyCategoryView,
    FamilyExpenseView,
    KalimatiPriceView,
    KalimatiScrapeLogView,
)

urlpatterns = [
    path("summary/", FamilySummaryView.as_view()),
    path("categories/", FamilyCategoryView.as_view()),
    path("categories/<int:id>/", FamilyCategoryView.as_view()),
    path("families/", FamilyView.as_view()),
    path("families/<int:id>/", FamilyView.as_view()),
    path("members/", FamilyMemberView.as_view()),
    path("members/<int:id>/", FamilyMemberView.as_view()),
    path("transactions/", FamilyTransactionView.as_view()),
    path("transactions/<int:id>/", FamilyTransactionView.as_view()),
    path("investments/", FamilyInvestmentView.as_view()),
    path("investments/<int:id>/", FamilyInvestmentView.as_view()),
    path("budgets/", FamilyBudgetView.as_view()),
    path("budgets/<int:id>/", FamilyBudgetView.as_view()),
    path("expenses/", FamilyExpenseView.as_view()),
    path("expenses/<int:id>/", FamilyExpenseView.as_view()),
    path("kalimati-prices/", KalimatiPriceView.as_view()),
    path("kalimati-logs/", KalimatiScrapeLogView.as_view()),
]