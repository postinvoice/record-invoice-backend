from django.db.models import Sum, Count
from django.db.models.functions import TruncMonth
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from apps.account.models import get_active_organization, Organization
from apps.family.models import (
    FamilyMember,
    FamilyTransaction,
    FamilyInvestment,
    FamilyBudget,
)
from apps.family.serializers import (
    FamilyMemberSerializer,
    FamilyTransactionSerializer,
    FamilyInvestmentSerializer,
    FamilyBudgetSerializer,
)


def _get_user_organization(user, request=None):
    org = get_active_organization(user, request=request)
    if not org:
        org = Organization.objects.filter(user=user).first()
    return org


# ---------------------------------------------------------------------------
# Family Members
# ---------------------------------------------------------------------------

class FamilyMemberView(APIView):
    def get(self, request):
        org = _get_user_organization(request.user, request=request)
        qs = FamilyMember.objects.filter(organization=org) if org else FamilyMember.objects.none()
        return Response(FamilyMemberSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        org = _get_user_organization(request.user, request=request)
        serializer = FamilyMemberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        member = serializer.save(organization=org, created_by=request.user)
        return Response(FamilyMemberSerializer(member).data, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        org = _get_user_organization(request.user, request=request)
        if not org:
            return Response({"detail": "No active organization."}, status=status.HTTP_404_NOT_FOUND)
        try:
            member = FamilyMember.objects.get(id=id, organization=org)
        except FamilyMember.DoesNotExist:
            return Response({"detail": "Member not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = FamilyMemberSerializer(member, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        org = _get_user_organization(request.user, request=request)
        try:
            member = FamilyMember.objects.get(id=id, organization=org)
        except FamilyMember.DoesNotExist:
            return Response({"detail": "Member not found."}, status=status.HTTP_404_NOT_FOUND)
        member.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Income & Expenses
# ---------------------------------------------------------------------------

class FamilyTransactionView(APIView):
    def get(self, request):
        org = _get_user_organization(request.user, request=request)
        qs = FamilyTransaction.objects.filter(organization=org) if org else FamilyTransaction.objects.none()
        transaction_type = request.query_params.get("transaction_type")
        if transaction_type in ("INCOME", "EXPENSE"):
            qs = qs.filter(transaction_type=transaction_type)
        member = request.query_params.get("member")
        if member:
            qs = qs.filter(member_id=member)
        scope = request.query_params.get("scope")
        if scope in ("PERSONAL", "SHARED"):
            qs = qs.filter(scope=scope)
        start = request.query_params.get("start")
        end = request.query_params.get("end")
        if start:
            qs = qs.filter(transaction_date__gte=start)
        if end:
            qs = qs.filter(transaction_date__lte=end)
        return Response(FamilyTransactionSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        org = _get_user_organization(request.user, request=request)
        serializer = FamilyTransactionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tx = serializer.save(organization=org, created_by=request.user)
        return Response(FamilyTransactionSerializer(tx).data, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        org = _get_user_organization(request.user, request=request)
        try:
            tx = FamilyTransaction.objects.get(id=id, organization=org)
        except FamilyTransaction.DoesNotExist:
            return Response({"detail": "Transaction not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = FamilyTransactionSerializer(tx, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        org = _get_user_organization(request.user, request=request)
        try:
            tx = FamilyTransaction.objects.get(id=id, organization=org)
        except FamilyTransaction.DoesNotExist:
            return Response({"detail": "Transaction not found."}, status=status.HTTP_404_NOT_FOUND)
        tx.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Investments
# ---------------------------------------------------------------------------

class FamilyInvestmentView(APIView):
    def get(self, request):
        org = _get_user_organization(request.user, request=request)
        qs = FamilyInvestment.objects.filter(organization=org) if org else FamilyInvestment.objects.none()
        return Response(FamilyInvestmentSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        org = _get_user_organization(request.user, request=request)
        serializer = FamilyInvestmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        inv = serializer.save(organization=org, created_by=request.user)
        return Response(FamilyInvestmentSerializer(inv).data, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        org = _get_user_organization(request.user, request=request)
        try:
            inv = FamilyInvestment.objects.get(id=id, organization=org)
        except FamilyInvestment.DoesNotExist:
            return Response({"detail": "Investment not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = FamilyInvestmentSerializer(inv, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        org = _get_user_organization(request.user, request=request)
        try:
            inv = FamilyInvestment.objects.get(id=id, organization=org)
        except FamilyInvestment.DoesNotExist:
            return Response({"detail": "Investment not found."}, status=status.HTTP_404_NOT_FOUND)
        inv.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Budget / Savings Goals
# ---------------------------------------------------------------------------

class FamilyBudgetView(APIView):
    def get(self, request):
        org = _get_user_organization(request.user, request=request)
        qs = FamilyBudget.objects.filter(organization=org) if org else FamilyBudget.objects.none()
        month = request.query_params.get("month")
        if month:
            qs = qs.filter(month=month)
        return Response(FamilyBudgetSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        org = _get_user_organization(request.user, request=request)
        serializer = FamilyBudgetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        budget, created = FamilyBudget.objects.update_or_create(
            organization=org,
            month=serializer.validated_data.get("month"),
            category=serializer.validated_data.get("category"),
            defaults=serializer.validated_data,
        )
        resp_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(FamilyBudgetSerializer(budget).data, status=resp_status)

    def delete(self, request, id):
        org = _get_user_organization(request.user, request=request)
        try:
            budget = FamilyBudget.objects.get(id=id, organization=org)
        except FamilyBudget.DoesNotExist:
            return Response({"detail": "Budget not found."}, status=status.HTTP_404_NOT_FOUND)
        budget.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Family Dashboard Summary
# ---------------------------------------------------------------------------

class FamilySummaryView(APIView):
    def get(self, request):
        org = _get_user_organization(request.user, request=request)
        if not org:
            return Response({"detail": "No active family."}, status=status.HTTP_404_NOT_FOUND)

        all_members = FamilyMember.objects.filter(organization=org)

        transactions = FamilyTransaction.objects.filter(organization=org, is_private=False)
        investments = FamilyInvestment.objects.filter(organization=org, is_private=False)

        income_total = transactions.filter(transaction_type="INCOME").aggregate(
            total=Sum("amount")
        )["total"] or 0
        expense_total = transactions.filter(transaction_type="EXPENSE").aggregate(
            total=Sum("amount")
        )["total"] or 0

        invested_total = investments.aggregate(total=Sum("invested_amount"))["total"] or 0
        value_total = investments.aggregate(total=Sum("current_value"))["total"] or 0

        budgets = FamilyBudget.objects.filter(organization=org)
        budget_total = budgets.aggregate(total=Sum("limit_amount"))["total"] or 0

        def _category_totals(transaction_type):
            return [
                {
                    "category": item["category"] or "Uncategorized",
                    "total": item["total"],
                }
                for item in (
                    transactions.filter(transaction_type=transaction_type)
                    .values("category")
                    .annotate(total=Sum("amount"))
                    .order_by("-total")
                )
                if item["total"]
            ]

        income_by_category = _category_totals("INCOME")
        expense_by_category = _category_totals("EXPENSE")

        member_summaries = []
        for mem in all_members:
            mt = transactions.filter(member=mem)
            inc = mt.filter(transaction_type="INCOME").aggregate(total=Sum("amount"))["total"] or 0
            exp = mt.filter(transaction_type="EXPENSE").aggregate(total=Sum("amount"))["total"] or 0
            personal_exp = mt.filter(transaction_type="EXPENSE", scope="PERSONAL").aggregate(total=Sum("amount"))["total"] or 0
            shared_exp = mt.filter(transaction_type="EXPENSE", scope="SHARED").aggregate(total=Sum("amount"))["total"] or 0
            inv_value = investments.filter(member=mem).aggregate(total=Sum("current_value"))["total"] or 0
            member_summaries.append(
                {
                    "member_id": mem.id,
                    "member_name": mem.name,
                    "relation": mem.relation,
                    "income_total": inc,
                    "expense_total": exp,
                    "personal_expense_total": personal_exp,
                    "shared_expense_total": shared_exp,
                    "net": inc - exp,
                    "investment_value_total": inv_value,
                    "transaction_count": mt.count(),
                }
            )

        if transactions.filter(member__isnull=True).exists():
            ut = transactions.filter(member__isnull=True)
            inc = ut.filter(transaction_type="INCOME").aggregate(total=Sum("amount"))["total"] or 0
            exp = ut.filter(transaction_type="EXPENSE").aggregate(total=Sum("amount"))["total"] or 0
            member_summaries.append(
                {
                    "member_id": None,
                    "member_name": "Unassigned",
                    "relation": None,
                    "income_total": inc,
                    "expense_total": exp,
                    "net": inc - exp,
                    "investment_value_total": 0,
                    "transaction_count": ut.count(),
                }
            )

        monthly_income = (
            transactions.filter(transaction_type="INCOME")
            .annotate(month=TruncMonth("transaction_date"))
            .values("month")
            .annotate(total=Sum("amount"))
            .order_by("-month")[:6]
        )

        monthly_expense = (
            transactions.filter(transaction_type="EXPENSE")
            .annotate(month=TruncMonth("transaction_date"))
            .values("month")
            .annotate(total=Sum("amount"))
            .order_by("-month")[:6]
        )

        personal_expense_total = transactions.filter(transaction_type="EXPENSE", scope="PERSONAL").aggregate(total=Sum("amount"))["total"] or 0
        shared_expense_total = transactions.filter(transaction_type="EXPENSE", scope="SHARED").aggregate(total=Sum("amount"))["total"] or 0
        personal_income_total = transactions.filter(transaction_type="INCOME", scope="PERSONAL").aggregate(total=Sum("amount"))["total"] or 0
        shared_income_total = transactions.filter(transaction_type="INCOME", scope="SHARED").aggregate(total=Sum("amount"))["total"] or 0

        data = {
            "member_count": all_members.count(),
            "income_total": income_total,
            "expense_total": expense_total,
            "personal_expense_total": personal_expense_total,
            "shared_expense_total": shared_expense_total,
            "personal_income_total": personal_income_total,
            "shared_income_total": shared_income_total,
            "net_savings": income_total - expense_total,
            "income_by_category": income_by_category,
            "expense_by_category": expense_by_category,
            "member_summaries": member_summaries,
            "invested_total": invested_total,
            "investment_value_total": value_total,
            "investment_gain_loss": value_total - invested_total,
            "budget_total": budget_total,
            "recent_transactions": FamilyTransactionSerializer(
                transactions[:5], many=True
            ).data,
            "monthly_income": [
                {
                    "month": item["month"].strftime("%Y-%m") if item["month"] else None,
                    "total": item["total"],
                }
                for item in monthly_income
            ],
            "monthly_expense": [
                {
                    "month": item["month"].strftime("%Y-%m") if item["month"] else None,
                    "total": item["total"],
                }
                for item in monthly_expense
            ],
        }
        return Response(data, status=status.HTTP_200_OK)