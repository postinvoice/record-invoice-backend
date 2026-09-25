from django.urls import path, include
from rest_framework.routers import DefaultRouter
from apps.organization.expense.views import ExpenseView, CategoryView, IncomeView

router = DefaultRouter()
# basename = "Create New Expense"
urlpatterns = [
    path("expense/", ExpenseView.as_view()),
    path("expense/<int:pk>/", ExpenseView.as_view()),
    path("income/", IncomeView.as_view()),
    path("income/<int:pk>/", IncomeView.as_view()),
    path("categories/", CategoryView.as_view()),
    path("categories", CategoryView.as_view()),
]
