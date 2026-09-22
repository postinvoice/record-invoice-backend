import http.cookiejar
from django.db import transaction
from django.db.models import Sum, Q
from django.db.models.functions import TruncMonth
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from apps.family.models import (
    Family,
    FamilyMember,
    FamilyTransaction,
    FamilyInvestment,
    FamilyBudget,
    FamilyCategory,
    FamilyExpense,
    FamilyIncome,
)
from apps.family.serializers import (
    FamilySerializer,
    FamilyMemberSerializer,
    FamilyTransactionSerializer,
    FamilyInvestmentSerializer,
    FamilyBudgetSerializer,
    FamilyCategorySerializer,
    FamilyExpenseSerializer,
    FamilyIncomeSerializer,
)


def get_family_user_ids(user):
    """
    Returns a set of User IDs that belong to the family network of `user`.
    A user is in the family network if they have FamilyMember records
    linked to them (as user, created_by, or matching email) that share the same family group.
    """
    from django.contrib.auth import get_user_model
    User = get_user_model()

    if not user or not user.is_authenticated:
        return set()

    user_ids = {user.id}

    # Find FamilyMembers directly linked to this user (user, created_by, or email)
    user_email = user.email.strip().lower() if getattr(user, "email", None) else None
    q = Q(user=user) | Q(created_by=user)
    if user_email:
        # Match email with case-insensitive and handle potential whitespace
        q |= Q(email__iexact=user_email) | Q(email__iexact=" " + user_email) | Q(email__iexact=user_email + " ") | Q(email__iexact=" " + user_email + " ")
    fms = FamilyMember.objects.filter(q)

    # Get all owner user IDs from these FamilyMembers
    owner_user_ids = set()
    for fm in fms:
        if fm.user_id:
            owner_user_ids.add(fm.user_id)
        if fm.created_by_id:
            owner_user_ids.add(fm.created_by_id)

    # Expand: find all FamilyMembers linked to these owner users
    # This captures the full family network
    if owner_user_ids:
        all_family_members = FamilyMember.objects.filter(
            Q(user_id__in=owner_user_ids) | Q(created_by_id__in=owner_user_ids)
        )
        for fm in all_family_members:
            if fm.user_id:
                owner_user_ids.add(fm.user_id)
            if fm.created_by_id:
                owner_user_ids.add(fm.created_by_id)

    user_ids.update(owner_user_ids)

    return user_ids


def get_user_families(user):
    """
    Returns a queryset of Family objects that the user belongs to.
    A user belongs to a family if they have a FamilyMember in that family.
    """
    if not user or not user.is_authenticated:
        return Family.objects.none()

    # Get FamilyMember IDs for this user
    member_ids = FamilyMember.objects.filter(
        Q(user=user) | Q(created_by=user)
    ).values_list("id", flat=True)

    # Get Family IDs from those members
    family_ids = FamilyMember.objects.filter(
        id__in=member_ids
    ).values_list("family_id", flat=True)

    return Family.objects.filter(id__in=family_ids)


# ---------------------------------------------------------------------------
# Family Categories
# ---------------------------------------------------------------------------


class FamilyCategoryView(APIView):
    def get(self, request):
        family_user_ids = get_family_user_ids(request.user)
        # Include global defaults (user=None) alongside family-specific categories
        qs = FamilyCategory.objects.filter(
            Q(user_id__in=family_user_ids) | Q(user__isnull=True)
        )

        if not qs.exists():
            default_income = [
                "Salary",
                "Freelance",
                "Business Profit",
                "Investments",
                "Gifts / Allowance",
                "Rental Income",
                "Other Income",
            ]
            default_expense = [
                "Groceries",
                "Utilities",
                "Rent / Mortgage",
                "Transportation",
                "Dining / Food",
                "Healthcare",
                "Education",
                "Entertainment",
                "Personal Care",
                "Shopping",
                "Miscellaneous",
            ]
            for name in default_income:
                FamilyCategory.objects.create(
                    name=name, type="INCOME", user=request.user
                )
            for name in default_expense:
                FamilyCategory.objects.create(
                    name=name, type="EXPENSE", user=request.user
                )
            qs = FamilyCategory.objects.filter(
                Q(user=request.user) | Q(user__isnull=True)
            )

        cat_type = request.query_params.get("type")
        if cat_type and cat_type.upper() in ("INCOME", "EXPENSE"):
            qs = qs.filter(type=cat_type.upper())
        return Response(
            FamilyCategorySerializer(qs, many=True).data, status=status.HTTP_200_OK
        )

    def post(self, request):
        data = (
            request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        )
        if "type" in data and isinstance(data["type"], str):
            data["type"] = data["type"].upper()
        serializer = FamilyCategorySerializer(data=data)
        serializer.is_valid(raise_exception=True)
        cat = serializer.save(user=request.user)
        return Response(
            FamilyCategorySerializer(cat).data, status=status.HTTP_201_CREATED
        )

    def patch(self, request, id):
        try:
            cat = FamilyCategory.objects.get(id=id)
        except FamilyCategory.DoesNotExist:
            return Response(
                {"detail": "Category not found."}, status=status.HTTP_404_NOT_FOUND
            )
        serializer = FamilyCategorySerializer(cat, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        try:
            cat = FamilyCategory.objects.get(id=id)
        except FamilyCategory.DoesNotExist:
            return Response(
                {"detail": "Category not found."}, status=status.HTTP_404_NOT_FOUND
            )
        cat.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Family Members
# ---------------------------------------------------------------------------


class FamilyMemberView(APIView):
    def get(self, request):
        family_user_ids = get_family_user_ids(request.user)
        qs = FamilyMember.objects.filter(
            Q(user_id__in=family_user_ids) | Q(created_by_id__in=family_user_ids)
        ).distinct()
        if not qs.exists():
            # Auto-create the user as Head of Family
            FamilyMember.objects.create(
                user=request.user,
                created_by=request.user,
                name=request.user.first_name or request.user.username or "Self",
                relation="HEAD",
                email=request.user.email,
            )
            qs = FamilyMember.objects.filter(user=request.user)
        return Response(
            FamilyMemberSerializer(qs, many=True).data, status=status.HTTP_200_OK
        )

    def post(self, request):
        serializer = FamilyMemberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data.get("email")
        if email:
            serializer.validated_data["email"] = email.strip()
        member = serializer.save(user=request.user, created_by=request.user)
        return Response(
            FamilyMemberSerializer(member).data, status=status.HTTP_201_CREATED
        )

    def patch(self, request, id):
        family_user_ids = get_family_user_ids(request.user)
        try:
            member = FamilyMember.objects.get(
                Q(id=id)
                & (
                    Q(user_id__in=family_user_ids)
                    | Q(created_by_id__in=family_user_ids)
                )
            )
        except FamilyMember.DoesNotExist:
            return Response(
                {"detail": "Member not found."}, status=status.HTTP_404_NOT_FOUND
            )
        serializer = FamilyMemberSerializer(member, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data.get("email")
        if email:
            serializer.validated_data["email"] = email.strip()
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        family_user_ids = get_family_user_ids(request.user)
        try:
            member = FamilyMember.objects.get(
                Q(id=id)
                & (
                    Q(user_id__in=family_user_ids)
                    | Q(created_by_id__in=family_user_ids)
                )
            )
        except FamilyMember.DoesNotExist:
            return Response(
                {"detail": "Member not found."}, status=status.HTTP_404_NOT_FOUND
            )
        member.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Family
# ---------------------------------------------------------------------------


class FamilyView(APIView):
    def get(self, request):
        families = get_user_families(request.user)
        return Response(
            FamilySerializer(families, many=True).data, status=status.HTTP_200_OK
        )

    def post(self, request):
        serializer = FamilySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        family = serializer.save(created_by=request.user)
        # Auto-add the creator as HEAD of family
        FamilyMember.objects.create(
            family=family,
            user=request.user,
            created_by=request.user,
            name=request.user.first_name or request.user.username or "Self",
            relation="HEAD",
            email=request.user.email,
        )
        return Response(
            FamilySerializer(family).data, status=status.HTTP_201_CREATED
        )

    def patch(self, request, id):
        try:
            family = Family.objects.get(id=id, created_by=request.user)
        except Family.DoesNotExist:
            return Response(
                {"detail": "Family not found."}, status=status.HTTP_404_NOT_FOUND
            )
        serializer = FamilySerializer(family, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        try:
            family = Family.objects.get(id=id, created_by=request.user)
        except Family.DoesNotExist:
            return Response(
                {"detail": "Family not found."}, status=status.HTTP_404_NOT_FOUND
            )
        family.delete()
        return Response(status=status.HTTP_200_OK)


class FamilyMembersView(APIView):
    """Get all members of a specific family for dropdowns (e.g., paid_by in shared expense)"""
    
    def get(self, request, family_id):
        try:
            family = Family.objects.get(id=family_id)
            if not FamilyMember.objects.filter(family=family, user=request.user).exists():
                return Response(
                    {"detail": "You are not a member of this family."}, 
                    status=status.HTTP_403_FORBIDDEN
                )
        except Family.DoesNotExist:
            return Response(
                {"detail": "Family not found."}, status=status.HTTP_404_NOT_FOUND
            )
        
        members = FamilyMember.objects.filter(family=family)
        serializer = FamilyMemberSerializer(members, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Family Expenses
# ---------------------------------------------------------------------------


class FamilyExpenseView(APIView):
    def get(self, request):
        families = get_user_families(request.user)
        family_ids = families.values_list("id", flat=True)

        qs = FamilyExpense.objects.filter(family_id__in=family_ids)

        family_id = request.query_params.get("family")
        if family_id:
            qs = qs.filter(family_id=family_id)

        category = request.query_params.get("category")
        if category:
            qs = qs.filter(category_id=category)

        paid_by = request.query_params.get("paid_by")
        if paid_by:
            qs = qs.filter(paid_by_id=paid_by)

        start = request.query_params.get("start")
        end = request.query_params.get("end")
        if start:
            qs = qs.filter(expense_date__gte=start)
        if end:
            qs = qs.filter(expense_date__lte=end)

        return Response(
            FamilyExpenseSerializer(qs, many=True).data, status=status.HTTP_200_OK
        )

    def post(self, request):
        raw_data = request.data

        items_list = []
        top_date = None
        top_remarks = ""

        if isinstance(raw_data, list):
            items_list = raw_data
        elif isinstance(raw_data, dict):
            top_date = raw_data.get("expense_date") or raw_data.get("date")
            top_remarks = raw_data.get("remarks") or raw_data.get("description") or ""

            if (
                "items" in raw_data
                and isinstance(raw_data["items"], list)
                and len(raw_data["items"]) > 0
            ):
                items_list = raw_data["items"]
            else:
                items_list = [raw_data]

        created_expenses = []
        with transaction.atomic():
            for item in items_list:
                if not isinstance(item, dict):
                    continue

                expense_date = item.get("expense_date") or item.get("date") or top_date
                if not expense_date:
                    expense_date = timezone.now().date()

                amount = float(
                    item.get("amount")
                    or item.get("price")
                    or item.get("total")
                    or 0
                )
                if amount <= 0:
                    continue

                family_id = item.get("family")
                if not family_id:
                    # Try to get user's first family
                    families = get_user_families(request.user)
                    if families.exists():
                        family_id = families.first().id
                    else:
                        continue

                # Verify user has access to this family
                try:
                    family = Family.objects.get(id=family_id, created_by=request.user)
                except Family.DoesNotExist:
                    # Check if user is a member of this family
                    if not FamilyMember.objects.filter(family_id=family_id, user=request.user).exists():
                        continue
                    family = Family.objects.get(id=family_id)

                cat_val = item.get("category")
                category_id = None
                if isinstance(cat_val, dict):
                    category_id = cat_val.get("id")
                elif isinstance(cat_val, (int, str)):
                    try:
                        category_id = int(cat_val)
                    except (ValueError, TypeError):
                        pass

                paid_by_id = item.get("paid_by") or item.get("paid_by_id") or item.get("paidBy")
                if isinstance(paid_by_id, dict):
                    paid_by_id = paid_by_id.get("id") or paid_by_id.get("value")

                # Resolve paid_by to FamilyMember
                resolved_paid_by_id = None
                if paid_by_id:
                    try:
                        member_id_int = int(paid_by_id)
                        # Try to find by FamilyMember ID
                        fm = FamilyMember.objects.filter(id=member_id_int, family=family).first()
                        if fm:
                            resolved_paid_by_id = fm.id
                        else:
                            # Try by User ID
                            fm = FamilyMember.objects.filter(user_id=member_id_int, family=family).first()
                            if fm:
                                resolved_paid_by_id = fm.id
                    except (ValueError, TypeError):
                        pass

                expense_data = {
                    "family": family.id,
                    "name": item.get("name") or item.get("description") or "Expense",
                    "description": item.get("description") or item.get("notes") or top_remarks,
                    "amount": amount,
                    "expense_date": expense_date,
                    "payment_method": item.get("payment_method") or "CASH",
                    "notes": item.get("notes") or item.get("remarks") or top_remarks,
                }
                if category_id is not None:
                    expense_data["category"] = category_id
                if resolved_paid_by_id is not None:
                    expense_data["paid_by"] = resolved_paid_by_id

                serializer = FamilyExpenseSerializer(data=expense_data)
                serializer.is_valid(raise_exception=True)
                expense_obj = serializer.save(created_by=request.user)
                created_expenses.append(FamilyExpenseSerializer(expense_obj).data)

        return Response(
            created_expenses
            if len(created_expenses) > 1
            else (created_expenses[0] if created_expenses else "Expense created"),
            status=status.HTTP_201_CREATED,
        )

    def patch(self, request, id):
        families = get_user_families(request.user)
        family_ids = families.values_list("id", flat=True)

        try:
            expense = FamilyExpense.objects.get(
                Q(id=id) & Q(family_id__in=family_ids)
            )
        except FamilyExpense.DoesNotExist:
            return Response(
                {"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND
            )

        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)

        if "paid_by" in data:
            paid_by_id = data["paid_by"]
            if isinstance(paid_by_id, dict):
                paid_by_id = paid_by_id.get("id") or paid_by_id.get("value")

            resolved_paid_by_id = None
            if paid_by_id:
                try:
                    member_id_int = int(paid_by_id)
                    fm = FamilyMember.objects.filter(id=member_id_int, family=expense.family).first()
                    if fm:
                        resolved_paid_by_id = fm.id
                    else:
                        fm = FamilyMember.objects.filter(user_id=member_id_int, family=expense.family).first()
                        if fm:
                            resolved_paid_by_id = fm.id
                except (ValueError, TypeError):
                    pass

            if resolved_paid_by_id is not None:
                data["paid_by"] = resolved_paid_by_id
            elif data["paid_by"] is not None:
                data["paid_by"] = None

        serializer = FamilyExpenseSerializer(expense, data=data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        families = get_user_families(request.user)
        family_ids = families.values_list("id", flat=True)

        try:
            expense = FamilyExpense.objects.get(
                Q(id=id) & Q(family_id__in=family_ids)
            )
        except FamilyExpense.DoesNotExist:
            return Response(
                {"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND
            )
        expense.delete()
        return Response(status=status.HTTP_200_OK)


class FamilyIncomeView(APIView):
    def get(self, request):
        families = get_user_families(request.user)
        family_ids = families.values_list("id", flat=True)

        qs = FamilyIncome.objects.filter(family_id__in=family_ids)

        family_id = request.query_params.get("family")
        if family_id:
            qs = qs.filter(family_id=family_id)

        category = request.query_params.get("category")
        if category:
            qs = qs.filter(category_id=category)

        received_by = request.query_params.get("received_by")
        if received_by:
            qs = qs.filter(received_by_id=received_by)

        start = request.query_params.get("start")
        end = request.query_params.get("end")
        if start:
            qs = qs.filter(income_date__gte=start)
        if end:
            qs = qs.filter(income_date__lte=end)

        return Response(
            FamilyIncomeSerializer(qs, many=True).data, status=status.HTTP_200_OK
        )

    def post(self, request):
        raw_data = request.data

        items_list = []
        top_date = None
        top_remarks = ""

        if isinstance(raw_data, list):
            items_list = raw_data
        elif isinstance(raw_data, dict):
            top_date = raw_data.get("income_date") or raw_data.get("date")
            top_remarks = raw_data.get("remarks") or raw_data.get("description") or ""

            if (
                "items" in raw_data
                and isinstance(raw_data["items"], list)
                and len(raw_data["items"]) > 0
            ):
                items_list = raw_data["items"]
            else:
                items_list = [raw_data]

        created_incomes = []
        with transaction.atomic():
            for item in items_list:
                if not isinstance(item, dict):
                    continue

                income_date = item.get("income_date") or item.get("date") or top_date
                if not income_date:
                    income_date = timezone.now().date()

                amount = float(
                    item.get("amount")
                    or item.get("price")
                    or item.get("total")
                    or 0
                )
                if amount <= 0:
                    continue

                family_id = item.get("family")
                if not family_id:
                    families = get_user_families(request.user)
                    if families.exists():
                        family_id = families.first().id
                    else:
                        continue

                try:
                    family = Family.objects.get(id=family_id, created_by=request.user)
                except Family.DoesNotExist:
                    if not FamilyMember.objects.filter(family_id=family_id, user=request.user).exists():
                        continue
                    family = Family.objects.get(id=family_id)

                cat_val = item.get("category")
                category_id = None
                if isinstance(cat_val, dict):
                    category_id = cat_val.get("id")
                elif isinstance(cat_val, (int, str)):
                    try:
                        category_id = int(cat_val)
                    except (ValueError, TypeError):
                        pass

                received_by_id = item.get("received_by") or item.get("received_by_id") or item.get("receivedBy")
                if isinstance(received_by_id, dict):
                    received_by_id = received_by_id.get("id") or received_by_id.get("value")

                resolved_received_by_id = None
                if received_by_id:
                    try:
                        member_id_int = int(received_by_id)
                        fm = FamilyMember.objects.filter(id=member_id_int, family=family).first()
                        if fm:
                            resolved_received_by_id = fm.id
                        else:
                            fm = FamilyMember.objects.filter(user_id=member_id_int, family=family).first()
                            if fm:
                                resolved_received_by_id = fm.id
                    except (ValueError, TypeError):
                        pass

                income_data = {
                    "family": family.id,
                    "name": item.get("name") or item.get("description") or "Income",
                    "description": item.get("description") or item.get("notes") or top_remarks,
                    "amount": amount,
                    "income_date": income_date,
                    "payment_method": item.get("payment_method") or "CASH",
                    "notes": item.get("notes") or item.get("remarks") or top_remarks,
                }
                if category_id is not None:
                    income_data["category"] = category_id
                if resolved_received_by_id is not None:
                    income_data["received_by"] = resolved_received_by_id

                serializer = FamilyIncomeSerializer(data=income_data)
                serializer.is_valid(raise_exception=True)
                income_obj = serializer.save(created_by=request.user)
                created_incomes.append(FamilyIncomeSerializer(income_obj).data)

        return Response(
            created_incomes
            if len(created_incomes) > 1
            else (created_incomes[0] if created_incomes else "Income created"),
            status=status.HTTP_201_CREATED,
        )

    def patch(self, request, id):
        families = get_user_families(request.user)
        family_ids = families.values_list("id", flat=True)

        try:
            income = FamilyIncome.objects.get(
                Q(id=id) & Q(family_id__in=family_ids)
            )
        except FamilyIncome.DoesNotExist:
            return Response(
                {"detail": "Income not found."}, status=status.HTTP_404_NOT_FOUND
            )

        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)

        if "received_by" in data:
            received_by_id = data["received_by"]
            if isinstance(received_by_id, dict):
                received_by_id = received_by_id.get("id") or received_by_id.get("value")

            resolved_received_by_id = None
            if received_by_id:
                try:
                    member_id_int = int(received_by_id)
                    fm = FamilyMember.objects.filter(id=member_id_int, family=income.family).first()
                    if fm:
                        resolved_received_by_id = fm.id
                    else:
                        fm = FamilyMember.objects.filter(user_id=member_id_int, family=income.family).first()
                        if fm:
                            resolved_received_by_id = fm.id
                except (ValueError, TypeError):
                    pass

            if resolved_received_by_id is not None:
                data["received_by"] = resolved_received_by_id
            elif data["received_by"] is not None:
                data["received_by"] = None

        serializer = FamilyIncomeSerializer(income, data=data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        families = get_user_families(request.user)
        family_ids = families.values_list("id", flat=True)

        try:
            income = FamilyIncome.objects.get(
                Q(id=id) & Q(family_id__in=family_ids)
            )
        except FamilyIncome.DoesNotExist:
            return Response(
                {"detail": "Income not found."}, status=status.HTTP_404_NOT_FOUND
            )
        income.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Income & Expenses (Legacy - FamilyTransaction)
# ---------------------------------------------------------------------------


class FamilyTransactionView(APIView):
    def get(self, request):
        family_user_ids = get_family_user_ids(request.user)
        
        # Get all FamilyMember IDs in this family network
        family_member_ids = FamilyMember.objects.filter(
            Q(user_id__in=family_user_ids) | Q(created_by_id__in=family_user_ids)
        ).values_list("id", flat=True)
        
        # Get families the user is a member of
        user_families = get_user_families(request.user)
        user_family_ids = user_families.values_list("id", flat=True)
        
        # Get all FamilyMember IDs in the user's families
        family_member_ids_in_families = FamilyMember.objects.filter(
            family_id__in=user_family_ids
        ).values_list("id", flat=True)
        
        # Combine both sets of member IDs
        all_family_member_ids = set(family_member_ids) | set(family_member_ids_in_families)
        
        qs = FamilyTransaction.objects.filter(
            Q(user=request.user)
            | (
                Q(user_id__in=family_user_ids)
                & Q(scope="SHARED")
                & Q(is_private=False)
            )
            | (
                Q(member_id__in=all_family_member_ids)
                & Q(scope="SHARED")
                & Q(is_private=False)
            )
            | (
                Q(paid_by_id__in=all_family_member_ids)
                & Q(scope="SHARED")
                & Q(is_private=False)
            )
        ).distinct()
        transaction_type = request.query_params.get("transaction_type")
        if transaction_type in ("INCOME", "EXPENSE"):
            qs = qs.filter(transaction_type=transaction_type)
        member = request.query_params.get("member")
        if member:
            qs = qs.filter(Q(member_id=member) | Q(member__user_id=member))
        paid_by = request.query_params.get("paid_by")
        if paid_by:
            qs = qs.filter(Q(paid_by_id=paid_by) | Q(paid_by__user_id=paid_by))
        scope = request.query_params.get("scope")
        if scope in ("PERSONAL", "SHARED"):
            qs = qs.filter(scope=scope)
        start = request.query_params.get("start")
        end = request.query_params.get("end")
        if start:
            qs = qs.filter(transaction_date__gte=start)
        if end:
            qs = qs.filter(transaction_date__lte=end)
        return Response(
            FamilyTransactionSerializer(qs, many=True).data, status=status.HTTP_200_OK
        )

    def post(self, request):
        raw_data = request.data

        items_list = []
        top_type = "EXPENSE"
        top_date = None
        top_remarks = ""

        if isinstance(raw_data, list):
            items_list = raw_data
        elif isinstance(raw_data, dict):
            top_type = raw_data.get("transaction_type") or "EXPENSE"
            top_date = raw_data.get("date") or raw_data.get("transaction_date")
            top_remarks = raw_data.get("remarks") or raw_data.get("description") or ""

            if (
                "items" in raw_data
                and isinstance(raw_data["items"], list)
                and len(raw_data["items"]) > 0
            ):
                items_list = raw_data["items"]
            else:
                items_list = [raw_data]

        created_txs = []
        with transaction.atomic():
            for item in items_list:
                if not isinstance(item, dict):
                    continue

                tx_type = item.get("transaction_type") or top_type
                tx_date = item.get("transaction_date") or item.get("date") or top_date
                if not tx_date:
                    tx_date = timezone.now().date()

                amount = float(
                    item.get("amount")
                    or item.get("price")
                    or item.get("row_total")
                    or 0
                )
                if amount <= 0:
                    continue

                cat_val = item.get("category")
                cat_str = ""
                if isinstance(cat_val, dict):
                    cat_str = cat_val.get("name") or ""
                elif isinstance(cat_val, str):
                    cat_str = cat_val
                elif cat_val is not None:
                    try:
                        cat_obj = FamilyCategory.objects.filter(id=int(cat_val)).first()
                        if cat_obj:
                            cat_str = cat_obj.name
                    except (ValueError, TypeError):
                        cat_str = str(cat_val)

                if not cat_str:
                    cat_str = ""

                member_id = item.get("member")
                if isinstance(member_id, dict):
                    member_id = member_id.get("id") or member_id.get("value")

                paid_by_id = item.get("paid_by") or item.get("paid_by_id") or item.get("paidBy")
                if isinstance(paid_by_id, dict):
                    paid_by_id = paid_by_id.get("id") or paid_by_id.get("value")

                if not paid_by_id and member_id:
                    paid_by_id = member_id

                def resolve_family_member_id(member_id_val, user):
                    """Resolve a member ID to a FamilyMember ID.
                    Accepts either a FamilyMember ID or a User ID."""
                    if not member_id_val:
                        return None
                    try:
                        member_id_int = int(member_id_val)
                        family_user_ids = get_family_user_ids(user)
                        # First try to find by FamilyMember ID across family users
                        fm = FamilyMember.objects.filter(
                            id=member_id_int, user_id__in=family_user_ids
                        ).first()
                        if fm:
                            return fm.id
                        # If not found, try to find by User ID across family users
                        fm = FamilyMember.objects.filter(
                            user_id=member_id_int, user_id__in=family_user_ids
                        ).first()
                        if fm:
                            return fm.id
                        fm = FamilyMember.objects.filter(id=member_id_int).first()
                        if fm:
                            return fm.id
                        return None
                    except (ValueError, TypeError):
                        return None

                resolved_member_id = resolve_family_member_id(member_id, request.user)
                resolved_paid_by_id = resolve_family_member_id(paid_by_id, request.user)

                if not resolved_paid_by_id and resolved_member_id:
                    resolved_paid_by_id = resolved_member_id

                scope = item.get("scope") or "PERSONAL"

                tx_data = {
                    "transaction_type": tx_type.upper(),
                    "category": cat_str,
                    "amount": amount,
                    "transaction_date": tx_date,
                    "payment_method": item.get("payment_method") or "CASH",
                    "scope": scope,
                    "is_private": bool(item.get("is_private", False)),
                    "notes": item.get("notes")
                    or item.get("remarks")
                    or item.get("name")
                    or top_remarks,
                }
                if resolved_member_id is not None:
                    tx_data["member"] = resolved_member_id
                if resolved_paid_by_id is not None:
                    tx_data["paid_by"] = resolved_paid_by_id

                serializer = FamilyTransactionSerializer(data=tx_data)
                serializer.is_valid(raise_exception=True)
                tx_obj = serializer.save(user=request.user, created_by=request.user)
                created_txs.append(FamilyTransactionSerializer(tx_obj).data)

                # Auto-add personal expense if shared expense is for a specific member
                # The personal expense should be added for the person who actually paid (paid_by)
                # If paid_by is not set but member is set, add for member
                # If both are the same, only add once
                if scope == "SHARED" and tx_type.upper() == "EXPENSE":
                    personal_member_id = None
                    if paid_by_id:
                        personal_member_id = int(paid_by_id)
                    elif member_id:
                        personal_member_id = int(member_id)
                    
                    if personal_member_id:
                        personal_tx_data = tx_data.copy()
                        personal_tx_data["scope"] = "PERSONAL"
                        personal_tx_data["member"] = personal_member_id
                        personal_tx_data["paid_by"] = personal_member_id
                        
                        original_notes = personal_tx_data.get("notes") or ""
                        personal_tx_data["notes"] = f"{original_notes} (Auto-added from shared expense)".strip()
                        
                        p_serializer = FamilyTransactionSerializer(data=personal_tx_data)
                        if p_serializer.is_valid():
                            # Get the FamilyMember to find the actual user who paid
                            personal_member = FamilyMember.objects.filter(id=personal_member_id).first()
                            personal_user = personal_member.user if personal_member else request.user
                            p_serializer.save(user=personal_user, created_by=request.user)

        return Response(
            created_txs
            if len(created_txs) > 1
            else (created_txs[0] if created_txs else "Transaction created"),
            status=status.HTTP_201_CREATED,
        )

    def patch(self, request, id):
        family_user_ids = get_family_user_ids(request.user)
        user_families = get_user_families(request.user)
        user_family_ids = user_families.values_list("id", flat=True)
        family_member_ids_in_families = FamilyMember.objects.filter(
            family_id__in=user_family_ids
        ).values_list("id", flat=True)
        
        try:
            tx = FamilyTransaction.objects.get(
                Q(id=id) & (
                    Q(user=request.user)
                    | Q(user_id__in=family_user_ids)
                    | Q(member_id__in=family_member_ids_in_families)
                    | Q(paid_by_id__in=family_member_ids_in_families)
                )
            )
        except FamilyTransaction.DoesNotExist:
            return Response(
                {"detail": "Transaction not found."}, status=status.HTTP_404_NOT_FOUND
            )

        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)

        def resolve_family_member_id(member_id_val, user):
            """Resolve member_id_val to FamilyMember ID.
            Accepts either a FamilyMember ID or a User ID."""
            if not member_id_val:
                return None
            try:
                member_id_int = int(member_id_val)
                family_user_ids = get_family_user_ids(user)
                
                # 1. Try direct FamilyMember ID lookup across family users
                fm = FamilyMember.objects.filter(
                    id=member_id_int, user_id__in=family_user_ids
                ).first()
                if fm:
                    return fm.id
                
                # 2. Try User ID lookup across family users
                fm = FamilyMember.objects.filter(
                    user_id=member_id_int, user_id__in=family_user_ids
                ).first()
                if fm:
                    return fm.id
                
                # 3. Fallback: direct FamilyMember ID (any user)
                fm = FamilyMember.objects.filter(id=member_id_int).first()
                if fm:
                    return fm.id
                
                # 4. Fallback: User ID (any user)
                fm = FamilyMember.objects.filter(user_id=member_id_int).first()
                if fm:
                    return fm.id
                    
                return None
            except (ValueError, TypeError):
                return None

        if "member" in data:
            resolved_member = resolve_family_member_id(data["member"], request.user)
            if resolved_member is not None:
                data["member"] = resolved_member
            else:
                data.pop("member", None)
        
        if "paid_by" in data:
            resolved_paid_by = resolve_family_member_id(data["paid_by"], request.user)
            if resolved_paid_by is not None:
                data["paid_by"] = resolved_paid_by
            elif data["paid_by"] is not None:
                # If paid_by was explicitly sent but couldn't resolve, 
                # fall back to member if available, or keep as null
                if "member" in data and data["member"]:
                    data["paid_by"] = data["member"]
                else:
                    data["paid_by"] = None

        serializer = FamilyTransactionSerializer(tx, data=data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        family_user_ids = get_family_user_ids(request.user)
        user_families = get_user_families(request.user)
        user_family_ids = user_families.values_list("id", flat=True)
        family_member_ids_in_families = FamilyMember.objects.filter(
            family_id__in=user_family_ids
        ).values_list("id", flat=True)
        
        try:
            tx = FamilyTransaction.objects.get(
                Q(id=id) & (
                    Q(user=request.user)
                    | Q(user_id__in=family_user_ids)
                    | Q(member_id__in=family_member_ids_in_families)
                    | Q(paid_by_id__in=family_member_ids_in_families)
                )
            )
        except FamilyTransaction.DoesNotExist:
            return Response(
                {"detail": "Transaction not found."}, status=status.HTTP_404_NOT_FOUND
            )
        tx.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Investments
# ---------------------------------------------------------------------------


class FamilyInvestmentView(APIView):
    def get(self, request):
        family_user_ids = get_family_user_ids(request.user)
        
        # Get all FamilyMember IDs in this family network
        family_member_ids = FamilyMember.objects.filter(
            Q(user_id__in=family_user_ids) | Q(created_by_id__in=family_user_ids)
        ).values_list("id", flat=True)
        
        # Get families the user is a member of
        user_families = get_user_families(request.user)
        user_family_ids = user_families.values_list("id", flat=True)
        
        # Get all FamilyMember IDs in the user's families
        family_member_ids_in_families = FamilyMember.objects.filter(
            family_id__in=user_family_ids
        ).values_list("id", flat=True)
        
        # Combine both sets of member IDs
        all_family_member_ids = set(family_member_ids) | set(family_member_ids_in_families)
        
        qs = FamilyInvestment.objects.filter(
            Q(user=request.user)
            | (Q(user_id__in=family_user_ids) & Q(is_private=False))
            | (Q(member_id__in=all_family_member_ids) & Q(is_private=False))
        ).distinct()
        return Response(
            FamilyInvestmentSerializer(qs, many=True).data, status=status.HTTP_200_OK
        )

    def post(self, request):
        is_many = isinstance(request.data, list)
        items_data = request.data if is_many else [request.data]

        created_investments = []
        from django.db import transaction

        def resolve_family_member_id(member_id_val, user):
            if not member_id_val:
                return None
            try:
                member_id_int = int(member_id_val)
                fm = FamilyMember.objects.filter(id=member_id_int, user=user).first()
                if fm:
                    return fm.id
                fm = FamilyMember.objects.filter(user_id=member_id_int, user=user).first()
                if fm:
                    return fm.id
                return None
            except (ValueError, TypeError):
                return None

        with transaction.atomic():
            for item in items_data:
                data = item.copy() if hasattr(item, "copy") else dict(item)
                if "member" in data:
                    resolved_member = resolve_family_member_id(data["member"], request.user)
                    if resolved_member is not None:
                        data["member"] = resolved_member
                    else:
                        data.pop("member", None)
                if "paid_by" in data:
                    resolved_paid_by = resolve_family_member_id(data["paid_by"], request.user)
                    if resolved_paid_by is not None:
                        data["paid_by"] = resolved_paid_by
                    else:
                        data.pop("paid_by", None)
                serializer = FamilyInvestmentSerializer(data=data)
                serializer.is_valid(raise_exception=True)
                inv = serializer.save(user=request.user, created_by=request.user)
                created_investments.append(FamilyInvestmentSerializer(inv).data)

        if is_many:
            return Response(created_investments, status=status.HTTP_201_CREATED)
        return Response(
            created_investments[0] if created_investments else {},
            status=status.HTTP_201_CREATED,
        )

    def patch(self, request, id):
        try:
            inv = FamilyInvestment.objects.get(id=id, user=request.user)
        except FamilyInvestment.DoesNotExist:
            return Response(
                {"detail": "Investment not found."}, status=status.HTTP_404_NOT_FOUND
            )

        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)

        def resolve_family_member_id(member_id_val, user):
            if not member_id_val:
                return None
            try:
                member_id_int = int(member_id_val)
                fm = FamilyMember.objects.filter(id=member_id_int, user=user).first()
                if fm:
                    return fm.id
                fm = FamilyMember.objects.filter(user_id=member_id_int, user=user).first()
                if fm:
                    return fm.id
                return None
            except (ValueError, TypeError):
                return None

        if "member" in data:
            resolved_member = resolve_family_member_id(data["member"], request.user)
            if resolved_member is not None:
                data["member"] = resolved_member
            else:
                data.pop("member", None)
        if "paid_by" in data:
            resolved_paid_by = resolve_family_member_id(data["paid_by"], request.user)
            if resolved_paid_by is not None:
                data["paid_by"] = resolved_paid_by
            else:
                data.pop("paid_by", None)

        serializer = FamilyInvestmentSerializer(inv, data=data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        try:
            inv = FamilyInvestment.objects.get(id=id, user=request.user)
        except FamilyInvestment.DoesNotExist:
            return Response(
                {"detail": "Investment not found."}, status=status.HTTP_404_NOT_FOUND
            )
        inv.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Budget / Savings Goals
# ---------------------------------------------------------------------------


class FamilyBudgetView(APIView):
    def get(self, request):
        family_user_ids = get_family_user_ids(request.user)
        user_families = get_user_families(request.user)
        user_family_ids = user_families.values_list("id", flat=True)
        
        # Get budgets from family members in user's families
        family_member_ids_in_families = FamilyMember.objects.filter(
            family_id__in=user_family_ids
        ).values_list("user_id", flat=True)
        
        all_user_ids = set(family_user_ids) | set(family_member_ids_in_families)
        
        qs = FamilyBudget.objects.filter(user_id__in=all_user_ids)
        month = request.query_params.get("month")
        if month:
            qs = qs.filter(month=month)
        return Response(
            FamilyBudgetSerializer(qs, many=True).data, status=status.HTTP_200_OK
        )

    def post(self, request):
        serializer = FamilyBudgetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        budget, created = FamilyBudget.objects.update_or_create(
            user=request.user,
            month=serializer.validated_data.get("month"),
            category=serializer.validated_data.get("category"),
            defaults=serializer.validated_data,
        )
        resp_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(FamilyBudgetSerializer(budget).data, status=resp_status)

    def delete(self, request, id):
        try:
            budget = FamilyBudget.objects.get(id=id, user=request.user)
        except FamilyBudget.DoesNotExist:
            return Response(
                {"detail": "Budget not found."}, status=status.HTTP_404_NOT_FOUND
            )
        budget.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Family Dashboard Summary
# ---------------------------------------------------------------------------


class FamilySummaryView(APIView):
    def get(self, request):
        family_user_ids = get_family_user_ids(request.user)
        
        # Get scope filter from query params: personal, shared, combined (default: combined)
        scope_filter = request.query_params.get("scope", "combined")
        
        # Get all FamilyMember IDs in this family network
        family_member_ids = FamilyMember.objects.filter(
            Q(user_id__in=family_user_ids) | Q(created_by_id__in=family_user_ids)
        ).values_list("id", flat=True)
        
        # Get families the user is a member of
        user_families = get_user_families(request.user)
        user_family_ids = user_families.values_list("id", flat=True)
        
        # Get all FamilyMember IDs in the user's families
        family_member_ids_in_families = FamilyMember.objects.filter(
            family_id__in=user_family_ids
        ).values_list("id", flat=True)
        
        # Combine both sets of member IDs
        all_family_member_ids = set(family_member_ids) | set(family_member_ids_in_families)
        
        all_members = FamilyMember.objects.filter(id__in=all_family_member_ids)
        
        # Get FamilyIncome and FamilyExpense for user's families
        family_incomes = FamilyIncome.objects.filter(family_id__in=user_family_ids)
        family_expenses = FamilyExpense.objects.filter(family_id__in=user_family_ids)
        
        # Get FamilyTransaction for backward compatibility (personal transactions)
        # Apply scope filter
        scope_q = Q()
        if scope_filter == "personal":
            scope_q &= Q(scope="PERSONAL")
        elif scope_filter == "shared":
            scope_q &= Q(scope="SHARED")
        
        base_q = (
            Q(user=request.user, is_private=False)
            | (
                Q(user_id__in=family_user_ids)
                & Q(is_private=False)
            )
            | (
                Q(member_id__in=all_family_member_ids)
                & Q(is_private=False)
            )
            | (
                Q(paid_by_id__in=all_family_member_ids)
                & Q(is_private=False)
            )
        ) & scope_q
        
        transactions = FamilyTransaction.objects.filter(base_q).distinct()
        
        # For combined scope, don't show income (as per user request)
        show_income = scope_filter != "combined"
        
        investments = FamilyInvestment.objects.filter(
            Q(user=request.user, is_private=False)
            | (Q(user_id__in=family_user_ids) & Q(is_private=False))
            | (Q(member_id__in=all_family_member_ids) & Q(is_private=False))
        ).distinct()
        
        # Income from FamilyIncome (shared) + FamilyTransaction (personal)
        income_total = (
            family_incomes.aggregate(total=Sum("amount"))["total"] or 0
        )
        if show_income:
            income_total += (
                transactions.filter(transaction_type="INCOME").aggregate(
                    total=Sum("amount")
                )["total"] or 0
            )
        
        # Expense from FamilyExpense (shared) + FamilyTransaction (personal)
        family_expense_total = family_expenses.aggregate(total=Sum("amount"))["total"] or 0
        expense_total = (
            transactions.filter(transaction_type="EXPENSE").aggregate(
                total=Sum("amount")
            )["total"] or 0
        ) + family_expense_total
        
        invested_total = (
            investments.aggregate(total=Sum("invested_amount"))["total"] or 0
        )
        value_total = investments.aggregate(total=Sum("current_value"))["total"] or 0
        
        # Get budgets from family members in user's families
        family_member_user_ids_in_families = FamilyMember.objects.filter(
            family_id__in=user_family_ids
        ).values_list("user_id", flat=True)
        
        all_user_ids = set(family_user_ids) | set(family_member_user_ids_in_families)
        
        budgets = FamilyBudget.objects.filter(user_id__in=all_user_ids)
        budget_total = budgets.aggregate(total=Sum("limit_amount"))["total"] or 0

        def _category_totals_income():
            # From FamilyIncome (shared)
            shared_cats = family_incomes.values("category__name").annotate(total=Sum("amount")).order_by("-total")
            # From FamilyTransaction (personal)
            personal_cats = transactions.filter(transaction_type="INCOME").values("category").annotate(total=Sum("amount")).order_by("-total")
            
            # Combine
            cat_map = {}
            for item in shared_cats:
                name = item["category__name"] or "Uncategorized"
                cat_map[name] = cat_map.get(name, 0) + item["total"]
            for item in personal_cats:
                name = item["category"] or "Uncategorized"
                cat_map[name] = cat_map.get(name, 0) + item["total"]
            
            return [{"category": k, "total": v} for k, v in sorted(cat_map.items(), key=lambda x: -x[1])]

        def _category_totals_expense():
            # From FamilyExpense (shared)
            shared_cats = family_expenses.values("category__name").annotate(total=Sum("amount")).order_by("-total")
            # From FamilyTransaction (personal)
            personal_cats = transactions.filter(transaction_type="EXPENSE").values("category").annotate(total=Sum("amount")).order_by("-total")
            
            # Combine
            cat_map = {}
            for item in shared_cats:
                name = item["category__name"] or "Uncategorized"
                cat_map[name] = cat_map.get(name, 0) + item["total"]
            for item in personal_cats:
                name = item["category"] or "Uncategorized"
                cat_map[name] = cat_map.get(name, 0) + item["total"]
            
            return [{"category": k, "total": v} for k, v in sorted(cat_map.items(), key=lambda x: -x[1])]

        income_by_category = _category_totals_income()
        expense_by_category = _category_totals_expense()

        member_summaries = []
        for mem in all_members:
            # Personal transactions for this member
            mt = transactions.filter(member=mem)
            inc = (
                mt.filter(transaction_type="INCOME").aggregate(total=Sum("amount"))["total"] or 0
            )
            exp = (
                mt.filter(transaction_type="EXPENSE").aggregate(total=Sum("amount"))["total"] or 0
            )
            personal_exp = (
                mt.filter(transaction_type="EXPENSE", scope="PERSONAL").aggregate(total=Sum("amount"))["total"] or 0
            )
            shared_exp = (
                mt.filter(transaction_type="EXPENSE", scope="SHARED").aggregate(total=Sum("amount"))["total"] or 0
            )
            
            # Shared family expenses paid by this member
            shared_family_exp = family_expenses.filter(paid_by=mem).aggregate(total=Sum("amount"))["total"] or 0
            # Shared family income received by this member
            shared_family_inc = family_incomes.filter(received_by=mem).aggregate(total=Sum("amount"))["total"] or 0
            
            total_exp = exp + shared_family_exp
            total_inc = inc + shared_family_inc
            
            inv_value = (
                investments.filter(member=mem).aggregate(total=Sum("current_value"))["total"] or 0
            )
            member_data = {
                "member_id": mem.id,
                "member_name": mem.name,
                "relation": mem.relation,
                "expense_total": total_exp,
                "personal_expense_total": personal_exp,
                "shared_expense_total": shared_exp + shared_family_exp,
                "investment_value_total": inv_value,
                "transaction_count": mt.count(),
            }
            if show_income:
                member_data["income_total"] = total_inc
                member_data["net"] = total_inc - total_exp
            else:
                member_data["net"] = -total_exp
            member_summaries.append(member_data)

        # Unassigned (no member)
        if transactions.filter(member__isnull=True).exists():
            ut = transactions.filter(member__isnull=True)
            inc = (
                ut.filter(transaction_type="INCOME").aggregate(total=Sum("amount"))["total"] or 0
            )
            exp = (
                ut.filter(transaction_type="EXPENSE").aggregate(total=Sum("amount"))["total"] or 0
            )
            unassigned_data = {
                "member_id": None,
                "member_name": "Unassigned",
                "relation": None,
                "expense_total": exp,
                "net": -exp,
                "investment_value_total": 0,
                "transaction_count": ut.count(),
            }
            if show_income:
                unassigned_data["income_total"] = inc
                unassigned_data["net"] = inc - exp
            member_summaries.append(unassigned_data)

        # Monthly income: from FamilyIncome + FamilyTransaction
        monthly_income_qs = family_incomes.annotate(month=TruncMonth("income_date")).values("month").annotate(total=Sum("amount")).order_by("-month")[:6]
        if show_income:
            monthly_tx_income = transactions.filter(transaction_type="INCOME").annotate(month=TruncMonth("transaction_date")).values("month").annotate(total=Sum("amount")).order_by("-month")[:6]
            # Combine monthly
            month_map = {}
            for item in monthly_income_qs:
                m = item["month"]
                if m:
                    month_map[m] = month_map.get(m, 0) + item["total"]
            for item in monthly_tx_income:
                m = item["month"]
                if m:
                    month_map[m] = month_map.get(m, 0) + item["total"]
            monthly_income = [{"month": k, "total": v} for k, v in sorted(month_map.items(), key=lambda x: x[0], reverse=True)[:6]]
        else:
            monthly_income = [{"month": item["month"], "total": item["total"]} for item in monthly_income_qs if item["month"]]

        # Monthly expense: from FamilyExpense + FamilyTransaction
        monthly_expense_qs = family_expenses.annotate(month=TruncMonth("expense_date")).values("month").annotate(total=Sum("amount")).order_by("-month")[:6]
        monthly_tx_expense = transactions.filter(transaction_type="EXPENSE").annotate(month=TruncMonth("transaction_date")).values("month").annotate(total=Sum("amount")).order_by("-month")[:6]
        
        month_map_exp = {}
        for item in monthly_expense_qs:
            m = item["month"]
            if m:
                month_map_exp[m] = month_map_exp.get(m, 0) + item["total"]
        for item in monthly_tx_expense:
            m = item["month"]
            if m:
                month_map_exp[m] = month_map_exp.get(m, 0) + item["total"]
        monthly_expense = [{"month": k, "total": v} for k, v in sorted(month_map_exp.items(), key=lambda x: x[0], reverse=True)[:6]]

        personal_expense_total = (
            transactions.filter(transaction_type="EXPENSE", scope="PERSONAL").aggregate(total=Sum("amount"))["total"] or 0
        )
        shared_expense_total = (
            transactions.filter(transaction_type="EXPENSE", scope="SHARED").aggregate(total=Sum("amount"))["total"] or 0
        ) + family_expense_total
        personal_income_total = (
            transactions.filter(transaction_type="INCOME", scope="PERSONAL").aggregate(total=Sum("amount"))["total"] or 0
        ) if show_income else 0
        shared_income_total = (
            transactions.filter(transaction_type="INCOME", scope="SHARED").aggregate(total=Sum("amount"))["total"] or 0
        ) if show_income else 0
        # Add family income to shared
        shared_income_total += family_incomes.aggregate(total=Sum("amount"))["total"] or 0

        data = {
            "member_count": all_members.count(),
            "expense_total": expense_total,
            "personal_expense_total": personal_expense_total,
            "shared_expense_total": shared_expense_total,
            "net_savings": (income_total - expense_total) if show_income else -expense_total,
            "expense_by_category": expense_by_category,
            "member_summaries": member_summaries,
            "invested_total": invested_total,
            "investment_value_total": value_total,
            "investment_gain_loss": value_total - invested_total,
            "budget_total": budget_total,
            "recent_transactions": FamilyTransactionSerializer(
                transactions[:5], many=True
            ).data,
            "recent_family_expenses": FamilyExpenseSerializer(
                family_expenses.order_by("-expense_date")[:5], many=True
            ).data,
            "recent_family_incomes": FamilyIncomeSerializer(
                family_incomes.order_by("-income_date")[:5], many=True
            ).data,
            "monthly_expense": [
                {
                    "month": item["month"].strftime("%Y-%m") if item["month"] else None,
                    "total": item["total"],
                }
                for item in monthly_expense
            ],
        }
        
        if show_income:
            data.update({
                "income_total": income_total,
                "personal_income_total": personal_income_total,
                "shared_income_total": shared_income_total,
                "income_by_category": income_by_category,
                "monthly_income": [
                    {
                        "month": item["month"].strftime("%Y-%m") if item["month"] else None,
                        "total": item["total"],
                    }
                    for item in monthly_income
                ],
            })
        return Response(data, status=status.HTTP_200_OK)


import urllib.request
import re
from django.core.cache import cache

NEPALI_DIGITS_TRANS = str.maketrans("०१२३४५६७८९", "0123456789")


def _parse_nepali_number(val: str) -> float:
    if not val:
        return 0.0
    clean = val.translate(NEPALI_DIGITS_TRANS)
    clean = re.sub(r"[^\d.]", "", clean)
    try:
        return float(clean)
    except (ValueError, TypeError):
        return 0.0


import datetime
import time
from apps.family.models import KalimatiScrapeLog, KalimatiPriceHistory


def _get_ts():
    return datetime.datetime.now().strftime("%H:%M:%S")


def _format_date_ymd(raw_val, default_date):
    if not raw_val:
        return str(default_date)
    nep_to_eng = str.maketrans("०१२३४५६७८९", "0123456789")
    s = str(raw_val).translate(nep_to_eng).strip()
    m = re.search(r"(\d{4})[-/\.](\d{1,2})[-/\.](\d{1,2})", s)
    if m:
        y, mm, dd = m.group(1), m.group(2).zfill(2), m.group(3).zfill(2)
        return f"{y}-{mm}-{dd}"
    return str(default_date)


def truncate_old_kalimati_history():
    cutoff = datetime.date.today() - datetime.timedelta(days=10)
    KalimatiPriceHistory.objects.filter(date__lt=cutoff).delete()


def fetch_or_scrape_kalimati_prices(lang="np", force=False, triggered_by="AUTO"):
    lang = "en" if str(lang).lower() == "en" else "np"
    today = datetime.date.today()
    cache_key = f"kalimati_prices_cache_{lang}_{today}"

    # 1. Check Redis Cache first
    if not force:
        try:
            cached = cache.get(cache_key)
            if cached and isinstance(cached, dict) and "success" in cached:
                res_data = dict(cached)
                res_data["from_cache"] = True
                res_data["source_type"] = "REDIS_CACHE"
                return res_data
        except Exception as cache_err:
            print("Redis cache read warning:", cache_err)

    # 2. Check DB History Table for Today
    db_items = list(KalimatiPriceHistory.objects.filter(date=today, lang=lang))
    if db_items and not force:
        last_log = (
            KalimatiScrapeLog.objects.filter(status="SUCCESS", lang=lang)
            .order_by("-created_at")
            .first()
        )
        scraped_at_dt = (
            last_log.created_at
            if last_log
            else (
                db_items[0].created_at
                if db_items and hasattr(db_items[0], "created_at")
                else None
            )
        )
        scraped_at = scraped_at_dt.isoformat() if scraped_at_dt else None
        scraped_at_formatted = (
            scraped_at_dt.strftime("%Y-%m-%d %H:%M:%S") if scraped_at_dt else None
        )

        as_of_date = str(today)
        if last_log and last_log.step_logs:
            for line in last_log.step_logs:
                if "As of Date BS:" in str(line):
                    candidate = str(line).split("As of Date BS:")[-1].strip()
                    if candidate and re.search(r"[0-9०-९]", candidate):
                        as_of_date = _format_date_ymd(candidate, today)
                        break

        items = _format_history_items(db_items, today, lang)
        as_of_label = f"As of Date: {as_of_date}"
        data = {
            "success": True,
            "lang": lang,
            "as_of_date": as_of_date,
            "as_of": as_of_date,
            "as_of_label": as_of_label,
            "scraped_at": scraped_at,
            "scraped_at_formatted": scraped_at_formatted,
            "date_bs": as_of_date,
            "date": str(today),
            "source": "Kalimati Fruits & Vegetable Market Development Board",
            "source_url": "https://kalimatimarket.gov.np/price",
            "total_items": len(items),
            "items": items,
            "from_cache": False,
            "source_type": "DATABASE",
        }
        try:
            cache.set(cache_key, data, 86400)
        except Exception as cache_err:
            print("Redis cache write warning:", cache_err)
        return data

    # 3. Not scraped yet today -> Scrape from live website
    now_dt = datetime.datetime.now()
    scraped_at = now_dt.isoformat()
    scraped_at_formatted = now_dt.strftime("%Y-%m-%d %H:%M:%S")

    logs = [
        f"[{_get_ts()}] Starting single daily scrape for lang={lang} (today={today}, mode={triggered_by})"
    ]
    try:
        scrape_log = KalimatiScrapeLog.objects.create(
            status="IN_PROGRESS",
            lang=lang,
            triggered_by=triggered_by,
            total_items=0,
            step_logs=logs,
        )
    except Exception as db_err:
        scrape_log = None
        logs.append(f"[{_get_ts()}] DB Log Notice: {db_err}")

    cookie_jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar))
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

    try:
        if lang == "en":
            logs.append(
                f"[{_get_ts()}] Setting language cookie: https://kalimatimarket.gov.np/lang/en"
            )
            lang_req = urllib.request.Request(
                "https://kalimatimarket.gov.np/lang/en", headers=headers
            )
            opener.open(lang_req, timeout=10)
        else:
            try:
                lang_req = urllib.request.Request(
                    "https://kalimatimarket.gov.np/lang/np", headers=headers
                )
                opener.open(lang_req, timeout=5)
            except Exception:
                pass

        url = "https://kalimatimarket.gov.np/price"
        logs.append(f"[{_get_ts()}] Requesting {url}")
        req = urllib.request.Request(url, headers=headers)
        with opener.open(req, timeout=12) as response:
            html = response.read().decode("utf-8")
            logs.append(f"[{_get_ts()}] Downloaded {len(html)} bytes")

            date_match = re.search(
                r"(?:संकलित दैनिक थोक मूल्य बारे जानकारी|Daily Wholesale Price Information|मूल्य जानकारी)\s*[-:]\s*([0-9\-\/२०-९]+|[^<]+)",
                html,
                re.IGNORECASE,
            )
            extracted_date = date_match.group(1).strip() if date_match else ""
            if not extracted_date:
                sec_match = re.search(
                    r"([0-9]{4}[-/\.][0-9]{1,2}[-/\.][0-9]{1,2}|[०-९]{4}[-/\.][०-९]{1,2}[-/\.][०-९]{1,2})",
                    html,
                )
                extracted_date = sec_match.group(1).strip() if sec_match else ""

            date_bs = _format_date_ymd(extracted_date, today)
            logs.append(f"[{_get_ts()}] As of Date BS: {date_bs}")

            rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.DOTALL)
            history_objs = []
            for r in rows:
                cols = [
                    re.sub(r"<[^>]+>", "", cell).strip()
                    for cell in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.DOTALL)
                ]
                if len(cols) >= 5 and cols[0] not in (
                    "कृषि उपज",
                    "Commodity",
                    "Particulars",
                ):
                    commodity = cols[0]
                    unit = cols[1]
                    min_val = _parse_nepali_number(cols[2])
                    max_val = _parse_nepali_number(cols[3])
                    avg_val = _parse_nepali_number(cols[4])

                    history_objs.append(
                        KalimatiPriceHistory(
                            commodity=commodity,
                            unit=unit,
                            date=today,
                            min_price=min_val,
                            max_price=max_val,
                            avg_price=avg_val,
                            min_price_str=cols[2],
                            max_price_str=cols[3],
                            avg_price_str=cols[4],
                            lang=lang,
                        )
                    )

            if not history_objs:
                raise Exception("No data found from scraping.")

            # Save / update in DB table (unique on commodity, date, lang)
            KalimatiPriceHistory.objects.bulk_create(
                history_objs,
                update_conflicts=True,
                unique_fields=["commodity", "date", "lang"],
                update_fields=[
                    "unit",
                    "min_price",
                    "max_price",
                    "avg_price",
                    "min_price_str",
                    "max_price_str",
                    "avg_price_str",
                ],
            )
            logs.append(
                f"[{_get_ts()}] Saved {len(history_objs)} records to DB table kalimati_price_history"
            )

            # Truncate data older than 10 days
            truncate_old_kalimati_history()
            logs.append(f"[{_get_ts()}] Truncated price history older than 10 days")

            # Format items with 1d, 3d, 7d, 10d changes
            all_today_db = list(
                KalimatiPriceHistory.objects.filter(date=today, lang=lang)
            )
            items = _format_history_items(all_today_db, today, lang)

            if scrape_log:
                scrape_log.status = "SUCCESS"
                scrape_log.total_items = len(items)
                scrape_log.step_logs = logs
                scrape_log.save()

            as_of_label = f"As of Date: {date_bs}"
            res_data = {
                "success": True,
                "lang": lang,
                "as_of_date": date_bs,
                "as_of": date_bs,
                "as_of_label": as_of_label,
                "scraped_at": scraped_at,
                "scraped_at_formatted": scraped_at_formatted,
                "date_bs": date_bs,
                "date": str(today),
                "source": "Kalimati Fruits & Vegetable Market Development Board",
                "source_url": "https://kalimatimarket.gov.np/price",
                "total_items": len(items),
                "items": items,
                "from_cache": False,
                "source_type": "LIVE_SCRAPE",
            }

            try:
                cache.set(cache_key, res_data, 86400)
            except Exception as cache_err:
                print("Redis cache write warning:", cache_err)
            return res_data

    except Exception as e:
        err_msg = str(e)
        logs.append(f"[{_get_ts()}] ERROR: {err_msg}")
        if scrape_log:
            scrape_log.status = "ERROR"
            scrape_log.error_message = err_msg
            scrape_log.step_logs = logs
            scrape_log.save()

        fallback_date = str(today)
        return {
            "success": False,
            "lang": lang,
            "error": err_msg,
            "as_of_date": fallback_date,
            "as_of": fallback_date,
            "as_of_label": f"As of Date: {fallback_date}",
            "scraped_at": scraped_at,
            "scraped_at_formatted": scraped_at_formatted,
            "date_bs": fallback_date,
            "source": "Kalimati Fruits & Vegetable Market Development Board",
            "source_url": "https://kalimatimarket.gov.np/price",
            "total_items": 0,
            "items": [],
        }


def _format_history_items(today_records, today, lang):
    # Lookup historical records for 1d, 3d, 7d, 10d
    d1 = today - datetime.timedelta(days=1)
    d3 = today - datetime.timedelta(days=3)
    d7 = today - datetime.timedelta(days=7)
    d10 = today - datetime.timedelta(days=10)

    past_records = list(
        KalimatiPriceHistory.objects.filter(
            lang=lang, date__in=[d1, d3, d7, d10]
        ).values("commodity", "date", "avg_price")
    )

    past_map = {}
    for p in past_records:
        key = (p["commodity"], p["date"])
        past_map[key] = float(p["avg_price"])

    items = []
    for rec in today_records:
        comm = rec.commodity
        curr_avg = float(rec.avg_price)

        p1 = past_map.get((comm, d1))
        p3 = past_map.get((comm, d3))
        p7 = past_map.get((comm, d7))
        p10 = past_map.get((comm, d10))

        change_1d = round(curr_avg - p1, 2) if p1 is not None else 0.0
        change_3d = round(curr_avg - p3, 2) if p3 is not None else 0.0
        change_7d = round(curr_avg - p7, 2) if p7 is not None else 0.0
        change_10d = round(curr_avg - p10, 2) if p10 is not None else 0.0

        items.append(
            {
                "id": rec.id,
                "commodity": rec.commodity,
                "unit": rec.unit,
                "date": str(rec.date),
                "min_price": float(rec.min_price),
                "max_price": float(rec.max_price),
                "avg_price": curr_avg,
                "min_price_str": rec.min_price_str,
                "max_price_str": rec.max_price_str,
                "avg_price_str": rec.avg_price_str,
                "change_1d": change_1d,
                "change_3d": change_3d,
                "change_7d": change_7d,
                "change_10d": change_10d,
                "created_at": rec.created_at.isoformat()
                if hasattr(rec, "created_at") and rec.created_at
                else None,
            }
        )
    return items


class KalimatiPriceView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, format=None):
        lang = request.query_params.get("lang", "np").lower()
        if lang not in ("np", "en"):
            lang = "np"
        force = request.query_params.get("force", "false").lower() in ("true", "1")
        data = fetch_or_scrape_kalimati_prices(
            lang=lang, force=force, triggered_by="USER_AUTO"
        )
        
        today = datetime.datetime.now().date()
        np_log = KalimatiScrapeLog.objects.filter(lang="np", created_at__date=today).order_by("-created_at").first()
        en_log = KalimatiScrapeLog.objects.filter(lang="en", created_at__date=today).order_by("-created_at").first()
        
        data["scrap_status"] = {
            "np": np_log.status if np_log else "PENDING",
            "en": en_log.status if en_log else "PENDING",
        }
        
        return Response(data, status=status.HTTP_200_OK)


class KalimatiScrapeLogView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, format=None):
        if not (
            request.user
            and request.user.is_authenticated
            and (
                getattr(request.user, "is_superuser", False)
                or getattr(request.user, "is_admin", False)
            )
        ):
            return Response(
                {"detail": "Forbidden. Superuser access required."},
                status=status.HTTP_403_FORBIDDEN,
            )
        logs = KalimatiScrapeLog.objects.all()[:30]
        data = [
            {
                "id": l.id,
                "status": l.status,
                "lang": l.lang,
                "triggered_by": l.triggered_by,
                "total_items": l.total_items,
                "error_message": l.error_message,
                "step_logs": l.step_logs,
                "created_at": l.created_at.strftime("%Y-%m-%d %H:%M:%S")
                if l.created_at
                else "",
            }
            for l in logs
        ]
        return Response({"success": True, "logs": data}, status=status.HTTP_200_OK)
