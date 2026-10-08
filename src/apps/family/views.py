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
    FamilyInvestment,
    FamilyBudget,
    FamilyCategory,
    FamilyExpense,
    FamilyIncome,
    FamilyLiability,
    FamilyLiabilityPayment
)
from apps.family.serializers import (
    FamilySerializer,
    FamilyMemberSerializer,
    FamilyInvestmentSerializer,
    FamilyBudgetSerializer,
    FamilyCategorySerializer,
    FamilyExpenseSerializer,
    FamilyIncomeSerializer,
    FamilyLiabilitySerializer,
    FamilyLiabilityPaymentSerializer
)


def get_user_families(user):
    """
    Returns a queryset of Family objects that the user belongs to.
    A user belongs to a family if they have a FamilyMember in that family
    (as user, member_user, or created_by), or if they created the family,
    or if their email/username matches a FamilyMember record.
    """
    if not user or not user.is_authenticated:
        return Family.objects.none()

    user_email = (
        user.email.strip().lower()
        if getattr(user, "email", None) and user.email.strip()
        else None
    )
    user_username = (
        user.username.strip().lower()
        if getattr(user, "username", None) and user.username.strip()
        else None
    )

    # Auto-link FamilyMember records that have matching email to this user
    if user_email:
        FamilyMember.objects.filter(
            Q(email__iexact=user_email)
            | Q(email__iexact=" " + user_email)
            | Q(email__iexact=user_email + " ")
            | Q(email__iexact=" " + user_email + " ")
        ).exclude(Q(user=user) & Q(member_user=user)).update(
            user=user, member_user=user
        )

    member_q = Q(user=user) | Q(member_user=user)
    if user_email:
        member_q |= (
            Q(email__iexact=user_email)
            | Q(email__iexact=" " + user_email)
            | Q(email__iexact=user_email + " ")
            | Q(email__iexact=" " + user_email + " ")
        )
    if user_username and "@" in user_username:
        member_q |= Q(email__iexact=user_username)

    family_ids = (
        FamilyMember.objects.filter(member_q)
        .exclude(family__isnull=True)
        .values_list("family_id", flat=True)
    )

    return Family.objects.filter(id__in=family_ids).distinct()


def get_family_user_ids(user):
    """
    Returns a set of User IDs that belong to the family network of `user`.
    A user is in the family network if they have FamilyMember records
    linked to them (as user, member_user, created_by, or matching email) that share the same family group.
    """
    from django.contrib.auth import get_user_model

    User = get_user_model()

    if not user or not user.is_authenticated:
        return set()

    user_ids = {user.id}

    user_email = user.email.strip().lower() if getattr(user, "email", None) else None

    q = Q(user=user) | Q(member_user=user)
    if user_email:
        q |= (
            Q(email__iexact=user_email)
            | Q(email__iexact=" " + user_email)
            | Q(email__iexact=user_email + " ")
            | Q(email__iexact=" " + user_email + " ")
        )
    fms = FamilyMember.objects.filter(q)

    owner_user_ids = set()
    for fm in fms:
        if fm.user_id:
            owner_user_ids.add(fm.user_id)
        if fm.member_user_id:
            owner_user_ids.add(fm.member_user_id)

    families = get_user_families(user)
    for f in families:
        for m in f.members.all():
            if m.user_id:
                owner_user_ids.add(m.user_id)
            if m.member_user_id:
                owner_user_ids.add(m.member_user_id)

    if owner_user_ids:
        all_family_members = FamilyMember.objects.filter(
            Q(user_id__in=owner_user_ids)
            | Q(member_user_id__in=owner_user_ids)
        )
        for fm in all_family_members:
            if fm.user_id:
                owner_user_ids.add(fm.user_id)
            if fm.member_user_id:
                owner_user_ids.add(fm.member_user_id)

    user_ids.update(owner_user_ids)

    return user_ids


def get_user_member_ids(user, family_ids=None):
    """
    Returns the IDs of FamilyMember records that strictly represent `user`.
    Identifies the user primarily by member_user, matching email (case-insensitive),
    or being the HEAD/self record of the family created by/for the user.
    Records with other emails or belonging to other members are strictly excluded.
    """
    if not user or not user.is_authenticated:
        return []

    user_email = (
        user.email.strip().lower()
        if getattr(user, "email", None) and user.email.strip()
        else None
    )

    qs = FamilyMember.objects.all()
    if family_ids is not None:
        qs = qs.filter(family_id__in=family_ids)

    # 1. Members directly linked via member_user
    member_user_ids = set(qs.filter(member_user=user).values_list("id", flat=True))

    # 2. Members with matching email
    email_member_ids = set()
    if user_email:
        email_members_qs = qs.filter(
            Q(email__iexact=user_email)
            | Q(email__iexact=" " + user_email)
            | Q(email__iexact=user_email + " ")
            | Q(email__iexact=" " + user_email + " ")
        )
        email_member_ids = set(email_members_qs.values_list("id", flat=True))
        # Keep member_user synced
        email_members_qs.filter(member_user__isnull=True).update(member_user=user)

    # 3. Head / self member created by or for user
    head_member_ids = set(
        qs.filter(
            Q(user=user),
            relation="HEAD"
)
        .filter(
            Q(email__isnull=True)
            | Q(email="")
            | (Q(email__iexact=user_email) if user_email else Q())
        )
        .values_list("id", flat=True)
    )

    # 3b. Name matching fallback for member created without email/member_user
    name_member_ids = set()
    user_names = set()
    if getattr(user, "first_name", None) and user.first_name.strip():
        user_names.add(user.first_name.strip().lower())
    if getattr(user, "username", None) and user.username.strip():
        user_names.add(user.username.strip().lower())
    if hasattr(user, "get_full_name") and user.get_full_name().strip():
        user_names.add(user.get_full_name().strip().lower())

    for uname in user_names:
        matched_qs = qs.filter(
            member_user__isnull=True
        ).filter(
            Q(email__isnull=True) | Q(email="") | (Q(email__iexact=user_email) if user_email else Q())
        ).filter(
            Q(name__iexact=uname)
            | Q(name__iexact=uname + " (self)")
            | Q(name__iexact=uname + " (Self)")
        )
        matched_ids = set(matched_qs.values_list("id", flat=True))
        if matched_ids:
            name_member_ids.update(matched_ids)
            matched_qs.update(member_user=user)

    result_ids = member_user_ids | email_member_ids | head_member_ids | name_member_ids

    # 4. Strictly exclude any member whose email belongs to someone else
    if user_email:
        other_email_ids = set(
            qs.filter(Q(email__isnull=False) & ~Q(email=""))
            .exclude(
                Q(email__iexact=user_email)
                | Q(email__iexact=" " + user_email)
                | Q(email__iexact=user_email + " ")
                | Q(email__iexact=" " + user_email + " ")
            )
            .values_list("id", flat=True)
        )
        result_ids = result_ids - other_email_ids

    # Exclude members where member_user is set to a different user
    other_member_user_ids = set(
        qs.filter(member_user__isnull=False).exclude(member_user=user).values_list("id", flat=True)
    )
    result_ids = result_ids - other_member_user_ids

    return list(result_ids)


def get_user_personal_expense_q(user, user_member_ids=None):
    """
    Q matching expenses that appear in `user`'s PERSONAL view:
    - the expense was paid by one of the user's family-member records.
    This applies regardless of the SHARED/PERSONAL scope, so a shared expense
    paid by Bipin shows in Bipin's personal view, one paid by Aanchal in
    Aanchal's, and so on.
    """
    if not user or not user.is_authenticated:
        return Q(pk__in=[])

    if user_member_ids is None:
        user_member_ids = get_user_member_ids(user)

    return (
        Q(paid_by_id__in=user_member_ids)
        | Q(paid_by__member_user=user)
        | Q(paid_by__user=user)
        | Q(paid_by__isnull=True)
    )


def get_user_personal_income_q(user, user_member_ids=None):
    """
    Builds a Q object to match personal incomes belonging strictly to `user`.
    """
    if not user or not user.is_authenticated:
        return Q(pk__in=[])

    user_email = (
        user.email.strip().lower()
        if getattr(user, "email", None) and user.email.strip()
        else None
    )

    q = Q(user=user)
    if user_email:
        q |= (
            Q(email__iexact=user_email)
            | Q(email__iexact=" " + user_email)
            | Q(email__iexact=user_email + " ")
            | Q(email__iexact=" " + user_email + " ")
        )

    if user_email:
        q &= ~(
            Q(email__isnull=False)
            & ~Q(email="")
            & ~Q(email__iexact=user_email)
            & ~Q(email__iexact=" " + user_email)
            & ~Q(email__iexact=user_email + " ")
            & ~Q(email__iexact=" " + user_email + " ")
            & ~Q(user=user)
        )

    # Strictly exclude records where user is set to a different user
    q &= ~(
        Q(user__isnull=False)
        & ~Q(user=user)
    )

    return q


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
        user_families = get_user_families(request.user)
        user_family_ids = list(user_families.values_list("id", flat=True))
        user_email = (
            request.user.email.strip().lower()
            if getattr(request.user, "email", None)
            else None
        )

        family_id = request.query_params.get("family") or request.query_params.get(
            "family_id"
        )
        if family_id:
            try:
                fid = int(family_id)
                if fid in user_family_ids:
                    user_family_ids = [fid]
            except (ValueError, TypeError):
                pass

        email_q = Q()
        if user_email:
            email_q = (
                Q(email__iexact=user_email)
                | Q(email__iexact=" " + user_email)
                | Q(email__iexact=user_email + " ")
                | Q(email__iexact=" " + user_email + " ")
            )

        if family_id:
            qs = FamilyMember.objects.filter(family_id__in=user_family_ids).distinct()
        else:
            qs = FamilyMember.objects.filter(
                Q(user_id__in=family_user_ids)
                | Q(family_id__in=user_family_ids)
                | email_q
            ).distinct()

        if not qs.exists() and not family_id:
            # Auto-create the user as Head of Family
            default_fam = user_families.first()
            FamilyMember.objects.create(
                family=default_fam,
                user=request.user,
                member_user=request.user,
                
                name=request.user.first_name or request.user.username or "Self",
                relation="HEAD",
                email=request.user.email
)
            qs = FamilyMember.objects.filter(user=request.user)
        return Response(
            FamilyMemberSerializer(qs, many=True, context={"request": request}).data,
            status=status.HTTP_200_OK
)

    def post(self, request):
        serializer = FamilyMemberSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data.get("email")
        if email:
            email = email.strip()
            serializer.validated_data["email"] = email

        from django.contrib.auth import get_user_model

        User = get_user_model()
        member_user = None
        if email:
            existing_user = User.objects.filter(email__iexact=email).first()
            if existing_user:
                member_user = existing_user
        elif serializer.validated_data.get("relation") == "HEAD":
            member_user = request.user

        family_val = serializer.validated_data.get("family")
        if not family_val:
            user_families = get_user_families(request.user)
            family_val = user_families.first()
            if not family_val:
                family_val = Family.objects.create(
                    name=f"{request.user.first_name or request.user.username}'s Family"
)

        member = serializer.save(
            family=family_val,
            user=member_user or request.user,
            member_user=member_user
)
        return Response(
            FamilyMemberSerializer(member, context={"request": request}).data,
            status=status.HTTP_201_CREATED
)

    def patch(self, request, id):
        family_user_ids = get_family_user_ids(request.user)
        user_families = get_user_families(request.user)
        user_family_ids = user_families.values_list("id", flat=True)
        try:
            member = FamilyMember.objects.get(
                Q(id=id)
                & (
                    Q(user_id__in=family_user_ids)
                    | Q(family_id__in=user_family_ids)
                )
            )
        except FamilyMember.DoesNotExist:
            return Response(
                {"detail": "Member not found."}, status=status.HTTP_404_NOT_FOUND
            )
        serializer = FamilyMemberSerializer(
            member, data=request.data, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data.get("email")
        if email:
            email = email.strip()
            serializer.validated_data["email"] = email
            from django.contrib.auth import get_user_model

            User = get_user_model()
            existing_user = User.objects.filter(email__iexact=email).first()
            if existing_user:
                serializer.save(user=existing_user, member_user=existing_user)
            else:
                serializer.save()
        else:
            serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        family_user_ids = get_family_user_ids(request.user)
        user_families = get_user_families(request.user)
        user_family_ids = user_families.values_list("id", flat=True)
        try:
            member = FamilyMember.objects.get(
                Q(id=id)
                & (
                    Q(user_id__in=family_user_ids)
                    | Q(family_id__in=user_family_ids)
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
        serializer = FamilySerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        family = serializer.save()
        # Auto-add the creator as HEAD of family
        FamilyMember.objects.create(
            family=family,
            user=request.user,
            member_user=request.user,
            
            name=request.user.first_name or request.user.username or "Self",
            relation="HEAD",
            email=request.user.email
)
        return Response(FamilySerializer(family).data, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        try:
            family = Family.objects.get(id=id, )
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
            family = Family.objects.get(id=id, )
        except Family.DoesNotExist:
            return Response(
                {"detail": "Family not found."}, status=status.HTTP_404_NOT_FOUND
            )
        family.delete()
        return Response(status=status.HTTP_200_OK)


class FamilyMembersView(APIView):
    """Get all members of a specific family for dropdowns (e.g., paid_by in shared expense)"""

    def get(self, request, family_id):
        families = get_user_families(request.user)
        family = families.filter(id=family_id).first()
        if not family:
            return Response(
                {"detail": "You are not a member of this family."},
                status=status.HTTP_403_FORBIDDEN
)

        members = FamilyMember.objects.filter(family=family)
        serializer = FamilyMemberSerializer(
            members, many=True, context={"request": request}
        )
        return Response(serializer.data, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Family Expenses
# ---------------------------------------------------------------------------


class FamilyExpenseView(APIView):
    def get(self, request, id=None):
        families = get_user_families(request.user)
        family_ids = list(families.values_list("id", flat=True))

        family_id = request.query_params.get("family") or request.query_params.get(
            "family_id"
        )
        if family_id:
            try:
                fid = int(family_id)
                if fid in family_ids:
                    family_ids = [fid]
            except (ValueError, TypeError):
                pass

        user_member_ids = get_user_member_ids(request.user, family_ids)
        user_expense_payer_q = get_user_personal_expense_q(
            request.user, user_member_ids
        )

        if id is not None:
            expense = (
                FamilyExpense.objects.filter(id=id, family_id__in=family_ids)
                .filter(Q(scope="SHARED") | (Q(scope="PERSONAL") & user_expense_payer_q))
                .select_related("category", "paid_by", "family")
                .first()
            )
            if not expense:
                return Response(
                    {"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND
                )
            return Response(
                FamilyExpenseSerializer(expense, context={"request": request}).data,
                status=status.HTTP_200_OK
)

        qs = FamilyExpense.objects.filter(family_id__in=family_ids).select_related(
            "category", "paid_by", "family"
        )

        category = request.query_params.get("category")
        if category:
            try:
                cat_id = int(category)
                qs = qs.filter(category_id=cat_id)
            except (ValueError, TypeError):
                qs = qs.filter(category__name__iexact=category)

        paid_by = (
            request.query_params.get("paid_by")
            or request.query_params.get("member")
            or request.query_params.get("member_id")
        )
        if paid_by:
            try:
                m_id = int(paid_by)
                qs = qs.filter(Q(paid_by_id=m_id) | Q(paid_by__user_id=m_id))
            except (ValueError, TypeError):
                qs = qs.filter(paid_by__name__icontains=paid_by)

        start = request.query_params.get("start") or request.query_params.get(
            "from_date"
        )
        end = request.query_params.get("end") or request.query_params.get("to_date")
        if start:
            qs = qs.filter(expense_date__gte=start)
        if end:
            qs = qs.filter(expense_date__lte=end)

        search = request.query_params.get("search") or request.query_params.get("q")
        if search:
            search = search.strip()
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(description__icontains=search)
                | Q(notes__icontains=search)
                | Q(category__name__icontains=search)
                | Q(paid_by__name__icontains=search)
            )

        payment_method = request.query_params.get("payment_method")
        if payment_method:
            qs = qs.filter(payment_method__iexact=payment_method)

        scope = request.query_params.get("scope")
        if scope and scope.upper() == "PERSONAL":
            qs = qs.filter(user_expense_payer_q)
        elif scope and scope.upper() == "SHARED":
            qs = qs.filter(scope="SHARED")
        else:
            qs = qs.filter(
                Q(scope="SHARED") | (Q(scope="PERSONAL") & user_expense_payer_q)
            )

        ordering = request.query_params.get("ordering")
        allowed_ordering = {
            "expense_date",
            "-expense_date",
            "amount",
            "-amount",
            "created_at",
            "-created_at",
            "name",
            "-name",
        }
        if ordering and ordering in allowed_ordering:
            qs = qs.order_by(ordering)
        else:
            qs = qs.order_by("-expense_date", "-created_at")

        return Response(
            FamilyExpenseSerializer(qs, many=True, context={"request": request}).data,
            status=status.HTTP_200_OK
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

        user_families = list(get_user_families(request.user))
        family_map = {f.id: f for f in user_families}
        first_family = user_families[0] if user_families else None

        created_expenses = []
        with transaction.atomic():
            for item in items_list:
                if not isinstance(item, dict):
                    continue

                expense_date = item.get("expense_date") or item.get("date") or top_date
                if not expense_date:
                    expense_date = timezone.now().date()

                amount = float(
                    item.get("amount") or item.get("price") or item.get("total") or 0
                )
                if amount <= 0:
                    continue

                family_id = item.get("family")
                family = None
                if family_id:
                    try:
                        family = family_map.get(int(family_id))
                    except (ValueError, TypeError):
                        pass
                else:
                    family = first_family

                if not family:
                    continue

                cat_val = item.get("category")
                category_id = None
                if isinstance(cat_val, dict):
                    category_id = cat_val.get("id")
                elif isinstance(cat_val, (int, str)):
                    try:
                        category_id = int(cat_val)
                    except (ValueError, TypeError):
                        pass

                paid_by_id = (
                    item.get("paid_by") or item.get("paid_by_id") or item.get("paidBy")
                )
                if isinstance(paid_by_id, dict):
                    paid_by_id = paid_by_id.get("id") or paid_by_id.get("value")

                resolved_paid_by_id = None
                if paid_by_id:
                    try:
                        member_id_int = int(paid_by_id)
                        fm = FamilyMember.objects.filter(
                            id=member_id_int, family=family
                        ).first()
                        if fm:
                            resolved_paid_by_id = fm.id
                        else:
                            fm = FamilyMember.objects.filter(
                                user_id=member_id_int, family=family
                            ).first()
                            if fm:
                                resolved_paid_by_id = fm.id
                    except (ValueError, TypeError):
                        pass

                scope_val = (item.get("scope") or "SHARED").upper()
                if scope_val not in ("PERSONAL", "SHARED"):
                    scope_val = "SHARED"

                if scope_val == "PERSONAL":
                    user_member_ids = get_user_member_ids(request.user, [family.id])
                    if not resolved_paid_by_id:
                        self_member = FamilyMember.objects.filter(id__in=user_member_ids).first()
                        if not self_member:
                            user_email = (
                                request.user.email.strip().lower()
                                if getattr(request.user, "email", None)
                                else None
                            )
                            self_member = (
                                FamilyMember.objects.filter(family=family)
                                .filter(
                                    Q(member_user=request.user)
                                    | (Q(email__iexact=user_email) if user_email else Q())
                                    | Q(user=request.user,  relation="HEAD")
                                )
                                .first()
                            )
                        if self_member:
                            resolved_paid_by_id = self_member.id

                expense_data = {
                    "family": family.id,
                    "name": item.get("name") or item.get("description") or "Expense",
                    "description": item.get("description")
                    or item.get("notes")
                    or top_remarks,
                    "amount": amount,
                    "expense_date": expense_date,
                    "payment_method": item.get("payment_method") or "CASH",
                    "scope": scope_val,
                    "notes": item.get("notes") or item.get("remarks") or top_remarks,
                }
                if category_id is not None:
                    expense_data["category"] = category_id
                if resolved_paid_by_id is not None:
                    expense_data["paid_by"] = resolved_paid_by_id

                serializer = FamilyExpenseSerializer(
                    data=expense_data, context={"request": request}
                )
                serializer.is_valid(raise_exception=True)
                expense_obj = serializer.save()
                created_expenses.append(expense_obj)

        if created_expenses:
            created_ids = [e.id for e in created_expenses]
            loaded_qs = FamilyExpense.objects.filter(id__in=created_ids).select_related(
                "category", "paid_by", "family"
            )
            serialized_data = FamilyExpenseSerializer(
                loaded_qs, many=True, context={"request": request}
            ).data
            return Response(
                serialized_data if len(serialized_data) > 1 else serialized_data[0],
                status=status.HTTP_201_CREATED
)

        return Response("Expense created", status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        families = get_user_families(request.user)
        family_ids = families.values_list("id", flat=True)
        user_member_ids = get_user_member_ids(request.user, family_ids)
        user_expense_payer_q = get_user_personal_expense_q(
            request.user, user_member_ids
        )

        try:
            expense = (
                FamilyExpense.objects.filter(id=id, family_id__in=family_ids)
                .filter(Q(scope="SHARED") | (Q(scope="PERSONAL") & user_expense_payer_q))
                .select_related("category", "paid_by", "family")
                .get()
            )
        except FamilyExpense.DoesNotExist:
            return Response(
                {"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND
            )

        data = (
            request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        )

        if "paid_by" in data:
            paid_by_id = data["paid_by"]
            if isinstance(paid_by_id, dict):
                paid_by_id = paid_by_id.get("id") or paid_by_id.get("value")

            resolved_paid_by_id = None
            if paid_by_id:
                try:
                    member_id_int = int(paid_by_id)
                    fm = FamilyMember.objects.filter(
                        id=member_id_int, family=expense.family
                    ).first()
                    if fm:
                        resolved_paid_by_id = fm.id
                    else:
                        fm = FamilyMember.objects.filter(
                            user_id=member_id_int, family=expense.family
                        ).first()
                        if fm:
                            resolved_paid_by_id = fm.id
                except (ValueError, TypeError):
                    pass

            if resolved_paid_by_id is not None:
                data["paid_by"] = resolved_paid_by_id
            elif data["paid_by"] is not None:
                data["paid_by"] = None

        serializer = FamilyExpenseSerializer(
            expense, data=data, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        saved_obj = serializer.save()
        refreshed = (
            FamilyExpense.objects.filter(id=saved_obj.id)
            .select_related("category", "paid_by", "family")
            .first()
        )
        return Response(
            FamilyExpenseSerializer(refreshed, context={"request": request}).data,
            status=status.HTTP_200_OK
)

    def delete(self, request, id):
        families = get_user_families(request.user)
        family_ids = families.values_list("id", flat=True)
        user_member_ids = get_user_member_ids(request.user, family_ids)
        user_expense_payer_q = get_user_personal_expense_q(
            request.user, user_member_ids
        )

        try:
            expense = FamilyExpense.objects.get(
                Q(id=id)
                & Q(family_id__in=family_ids)
                & (Q(scope="SHARED") | (Q(scope="PERSONAL") & user_expense_payer_q))
            )
        except FamilyExpense.DoesNotExist:
            return Response(
                {"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND
            )
        expense.delete()
        return Response(status=status.HTTP_200_OK)


class FamilyIncomeView(APIView):
    def get(self, request, id=None):
        families = get_user_families(request.user)
        family_ids = list(families.values_list("id", flat=True))

        family_id = request.query_params.get("family") or request.query_params.get(
            "family_id"
        )
        if family_id:
            try:
                fid = int(family_id)
                if fid in family_ids:
                    family_ids = [fid]
            except (ValueError, TypeError):
                pass

        user_income_receiver_q = get_user_personal_income_q(request.user)

        if id is not None:
            income = (
                FamilyIncome.objects.filter(id=id, family_id__in=family_ids)
                .filter(user_income_receiver_q)
                .select_related("category", "family", "user")
                .first()
            )
            if not income:
                return Response(
                    {"detail": "Income not found."}, status=status.HTTP_404_NOT_FOUND
                )
            return Response(
                FamilyIncomeSerializer(income, context={"request": request}).data,
                status=status.HTTP_200_OK
)

        qs = (
            FamilyIncome.objects.filter(family_id__in=family_ids)
            .filter(user_income_receiver_q)
            .select_related("category", "family", "user")
        )

        category = request.query_params.get("category")
        if category:
            try:
                cat_id = int(category)
                qs = qs.filter(category_id=cat_id)
            except (ValueError, TypeError):
                qs = qs.filter(category__name__iexact=category)

        email_param = request.query_params.get("email")
        if email_param:
            qs = qs.filter(email__iexact=email_param.strip())

        user_param = (
            request.query_params.get("user")
            or request.query_params.get("user_id")
            or request.query_params.get("member")
            or request.query_params.get("member_id")
            or request.query_params.get("received_by")
        )
        if user_param:
            try:
                u_id = int(user_param)
                qs = qs.filter(Q(user_id=u_id) )
            except (ValueError, TypeError):
                qs = qs.filter(
                    Q(email__icontains=user_param)
                    | Q(user__first_name__icontains=user_param)
                    | Q(user__username__icontains=user_param)
                )

        start = request.query_params.get("start") or request.query_params.get(
            "from_date"
        )
        end = request.query_params.get("end") or request.query_params.get("to_date")
        if start:
            qs = qs.filter(income_date__gte=start)
        if end:
            qs = qs.filter(income_date__lte=end)

        search = request.query_params.get("search") or request.query_params.get("q")
        if search:
            search = search.strip()
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(description__icontains=search)
                | Q(notes__icontains=search)
                | Q(category__name__icontains=search)
                | Q(email__icontains=search)
                | Q(user__first_name__icontains=search)
                | Q(user__username__icontains=search)
            )

        payment_method = request.query_params.get("payment_method")
        if payment_method:
            qs = qs.filter(payment_method__iexact=payment_method)

        scope = request.query_params.get("scope")
        if scope and scope.upper() == "PERSONAL":
            qs = qs.filter(scope="PERSONAL")
        elif scope and scope.upper() == "SHARED":
            qs = qs.filter(scope="SHARED")

        ordering = request.query_params.get("ordering")
        allowed_ordering = {
            "income_date",
            "-income_date",
            "amount",
            "-amount",
            "created_at",
            "-created_at",
            "name",
            "-name",
        }
        if ordering and ordering in allowed_ordering:
            qs = qs.order_by(ordering)
        else:
            qs = qs.order_by("-income_date", "-created_at")

        return Response(
            FamilyIncomeSerializer(qs, many=True, context={"request": request}).data,
            status=status.HTTP_200_OK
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

        user_families = list(get_user_families(request.user))
        family_map = {f.id: f for f in user_families}
        first_family = user_families[0] if user_families else None

        created_incomes = []
        with transaction.atomic():
            for item in items_list:
                if not isinstance(item, dict):
                    continue

                income_date = item.get("income_date") or item.get("date") or top_date
                if not income_date:
                    income_date = timezone.now().date()

                amount = float(
                    item.get("amount") or item.get("price") or item.get("total") or 0
                )
                if amount <= 0:
                    continue

                family_id = item.get("family")
                family = None
                if family_id:
                    try:
                        family = family_map.get(int(family_id))
                    except (ValueError, TypeError):
                        pass
                else:
                    family = first_family

                if not family:
                    continue

                cat_val = item.get("category")
                category_id = None
                if isinstance(cat_val, dict):
                    category_id = cat_val.get("id")
                elif isinstance(cat_val, (int, str)):
                    try:
                        category_id = int(cat_val)
                    except (ValueError, TypeError):
                        pass

                scope_val = (item.get("scope") or "SHARED").upper()
                if scope_val not in ("PERSONAL", "SHARED"):
                    scope_val = "SHARED"

                income_data = {
                    "family": family.id,
                    "name": item.get("name") or item.get("description") or "Income",
                    "description": item.get("description")
                    or item.get("notes")
                    or top_remarks,
                    "amount": amount,
                    "income_date": income_date,
                    "payment_method": item.get("payment_method") or "CASH",
                    "scope": scope_val,
                    "notes": item.get("notes") or item.get("remarks") or top_remarks,
                    "email": item.get("email") or request.user.email or "",
                }
                if category_id is not None:
                    income_data["category"] = category_id
                if item.get("user"):
                    income_data["user"] = item.get("user")

                serializer = FamilyIncomeSerializer(
                    data=income_data, context={"request": request}
                )
                serializer.is_valid(raise_exception=True)
                income_obj = serializer.save(
                    user=request.user,
                    email=item.get("email") or request.user.email or ""
)
                created_incomes.append(income_obj)

        if created_incomes:
            created_ids = [i.id for i in created_incomes]
            loaded_qs = FamilyIncome.objects.filter(id__in=created_ids).select_related(
                "category", "family", "user"
            )
            serialized_data = FamilyIncomeSerializer(
                loaded_qs, many=True, context={"request": request}
            ).data
            return Response(
                serialized_data if len(serialized_data) > 1 else serialized_data[0],
                status=status.HTTP_201_CREATED
)

        return Response("Income created", status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        families = get_user_families(request.user)
        family_ids = families.values_list("id", flat=True)
        user_income_receiver_q = get_user_personal_income_q(request.user)

        try:
            income = (
                FamilyIncome.objects.filter(id=id, family_id__in=family_ids)
                .filter(user_income_receiver_q)
                .select_related("category", "family", "user")
                .get()
            )
        except FamilyIncome.DoesNotExist:
            return Response(
                {"detail": "Income not found."}, status=status.HTTP_404_NOT_FOUND
            )

        data = (
            request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        )

        serializer = FamilyIncomeSerializer(
            income, data=data, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        saved_obj = serializer.save()
        refreshed = (
            FamilyIncome.objects.filter(id=saved_obj.id)
            .select_related("category", "family", "user")
            .first()
        )
        return Response(
            FamilyIncomeSerializer(refreshed, context={"request": request}).data,
            status=status.HTTP_200_OK
)

    def delete(self, request, id):
        families = get_user_families(request.user)
        family_ids = families.values_list("id", flat=True)
        user_income_receiver_q = get_user_personal_income_q(request.user)

        try:
            income = FamilyIncome.objects.get(
                Q(id=id)
                & Q(family_id__in=family_ids)
                & user_income_receiver_q
            )
        except FamilyIncome.DoesNotExist:
            return Response(
                {"detail": "Income not found."}, status=status.HTTP_404_NOT_FOUND
            )
        income.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Income & Expenses (FamilyExpense / FamilyIncome abstraction for /transactions/)
# ---------------------------------------------------------------------------


class FamilyTransactionView(APIView):
    def get(self, request):
        user_families = get_user_families(request.user)
        user_family_ids = list(user_families.values_list("id", flat=True))

        family_id = request.query_params.get("family") or request.query_params.get(
            "family_id"
        )
        if family_id:
            try:
                fid = int(family_id)
                if fid in user_family_ids:
                    user_family_ids = [fid]
            except (ValueError, TypeError):
                pass

        user_member_ids = get_user_member_ids(request.user, user_family_ids)
        user_tx_expense_payer_q = get_user_personal_expense_q(
            request.user, user_member_ids
        )
        user_tx_income_receiver_q = get_user_personal_income_q(
            request.user, user_member_ids
        )

        scope = request.query_params.get("scope")
        if scope:
            scope = scope.upper()

        if scope == "PERSONAL":
            expenses = (
                FamilyExpense.objects.filter(family_id__in=user_family_ids)
                .filter(user_tx_expense_payer_q)
                .distinct()
            )
            incomes = (
                FamilyIncome.objects.filter(family_id__in=user_family_ids)
                .filter(user_tx_income_receiver_q)
                .distinct()
            )
        elif scope == "SHARED":
            expenses = FamilyExpense.objects.filter(
                family_id__in=user_family_ids, scope="SHARED"
            ).distinct()
            incomes = (
                FamilyIncome.objects.filter(family_id__in=user_family_ids, scope="SHARED")
                .filter(user_tx_income_receiver_q)
                .distinct()
            )
        else:
            expenses = (
                FamilyExpense.objects.filter(family_id__in=user_family_ids)
                .filter(
                    Q(scope="SHARED") | (Q(scope="PERSONAL") & user_tx_expense_payer_q)
                )
                .distinct()
            )
            incomes = (
                FamilyIncome.objects.filter(family_id__in=user_family_ids)
                .filter(user_tx_income_receiver_q)
                .distinct()
            )

        category = request.query_params.get("category")
        if category:
            try:
                cat_id = int(category)
                expenses = expenses.filter(category_id=cat_id)
                incomes = incomes.filter(category_id=cat_id)
            except (ValueError, TypeError):
                expenses = expenses.filter(category__name__iexact=category)
                incomes = incomes.filter(category__name__iexact=category)

        search = request.query_params.get("search") or request.query_params.get("q")
        if search:
            search = search.strip()
            expenses = expenses.filter(
                Q(name__icontains=search)
                | Q(description__icontains=search)
                | Q(notes__icontains=search)
                | Q(category__name__icontains=search)
                | Q(paid_by__name__icontains=search)
            )
            incomes = incomes.filter(
                Q(name__icontains=search)
                | Q(description__icontains=search)
                | Q(notes__icontains=search)
                | Q(category__name__icontains=search)
                | Q(email__icontains=search)
                | Q(user__first_name__icontains=search)
                | Q(user__username__icontains=search)
            )

        transaction_type = request.query_params.get("transaction_type")
        if transaction_type:
            tt = transaction_type.upper()
            if tt == "EXPENSE":
                incomes = FamilyIncome.objects.none()
            elif tt == "INCOME":
                expenses = FamilyExpense.objects.none()

        member = request.query_params.get("member") or request.query_params.get(
            "paid_by"
        )
        if member:
            try:
                m_id = int(member)
                expenses = expenses.filter(
                    Q(paid_by_id=m_id) | Q(paid_by__user_id=m_id)
                )
                incomes = incomes.filter(Q(user_id=m_id) )
            except (ValueError, TypeError):
                incomes = incomes.filter(
                    Q(email__icontains=member)
                    | Q(user__first_name__icontains=member)
                    | Q(user__username__icontains=member)
                )

        start = request.query_params.get("start") or request.query_params.get(
            "from_date"
        )
        end = request.query_params.get("end") or request.query_params.get("to_date")
        if start:
            expenses = expenses.filter(expense_date__gte=start)
            incomes = incomes.filter(income_date__gte=start)
        if end:
            expenses = expenses.filter(expense_date__lte=end)
            incomes = incomes.filter(income_date__lte=end)

        tx_list = []
        for exp in expenses.select_related("paid_by", "category", "family"):
            tx_list.append(
                {
                    "id": exp.id,
                    "family": exp.family_id,
                    "member": exp.paid_by_id,
                    "member_name": exp.paid_by.name if exp.paid_by else None,
                    "paid_by": exp.paid_by_id,
                    "paid_by_name": exp.paid_by.name if exp.paid_by else None,
                    "transaction_type": "EXPENSE",
                    "category": exp.category.name if exp.category else None,
                    "amount": str(exp.amount),
                    "transaction_date": exp.expense_date,
                    "transaction_bs_date": exp.expense_bs_date,
                    "payment_method": exp.payment_method,
                    "scope": exp.scope or "SHARED",
                    "is_private": exp.is_private,
                    "notes": exp.notes or exp.description or exp.name,
                    "created_at": exp.created_at,
                }
            )

        for inc in incomes.select_related("category", "family", "user"):
            user_display_name = (
                (inc.user.first_name or inc.user.username)
                if inc.user
                else (
                    inc.created_by.first_name or inc.created_by.username
                    if inc.created_by
                    else None
                )
            )
            tx_list.append(
                {
                    "id": inc.id,
                    "family": inc.family_id,
                    "user": inc.user_id,
                    "user_name": user_display_name,
                    "email": inc.email or (inc.user.email if inc.user else None),
                    "member": None,
                    "member_name": user_display_name,
                    "paid_by": None,
                    "paid_by_name": user_display_name,
                    "transaction_type": "INCOME",
                    "category": inc.category.name if inc.category else None,
                    "amount": str(inc.amount),
                    "transaction_date": inc.income_date,
                    "transaction_bs_date": inc.income_bs_date,
                    "payment_method": inc.payment_method,
                    "scope": inc.scope or "SHARED",
                    "is_private": inc.is_private,
                    "notes": inc.notes or inc.description or inc.name,
                    "created_at": inc.created_at,
                }
            )

        tx_list.sort(
            key=lambda x: (
                str(x.get("transaction_date") or ""),
                str(x.get("created_at") or "")
),
            reverse=True
)
        return Response(tx_list, status=status.HTTP_200_OK)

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

        user_families = get_user_families(request.user)
        default_family = user_families.first()
        if not default_family:
            default_family = Family.objects.create(
                name=f"{request.user.get_full_name() or request.user.username}'s Family"
)
            FamilyMember.objects.create(
                family=default_family,
                user=request.user,
                member_user=request.user,
                
                name=request.user.get_full_name() or request.user.username,
                relation="HEAD",
                email=request.user.email
)

        created_records = []
        with transaction.atomic():
            for item in items_list:
                if not isinstance(item, dict):
                    continue

                tx_type = (item.get("transaction_type") or top_type).upper()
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

                family_id = item.get("family")
                target_family = default_family
                if family_id:
                    matched_fam = user_families.filter(id=family_id).first()
                    if matched_fam:
                        target_family = matched_fam

                cat_val = item.get("category")
                category_obj = None
                if isinstance(cat_val, dict):
                    c_id = cat_val.get("id")
                    if c_id:
                        category_obj = FamilyCategory.objects.filter(id=c_id).first()
                    if not category_obj and cat_val.get("name"):
                        category_obj = FamilyCategory.objects.filter(
                            name__iexact=cat_val["name"]
                        ).first()
                elif isinstance(cat_val, int):
                    category_obj = FamilyCategory.objects.filter(id=cat_val).first()
                elif isinstance(cat_val, str) and cat_val.strip():
                    category_obj = FamilyCategory.objects.filter(
                        name__iexact=cat_val.strip()
                    ).first()
                    if not category_obj:
                        category_obj = FamilyCategory.objects.create(
                            name=cat_val.strip(),
                            type=tx_type,
                            user=request.user
)

                paid_by_val = (
                    item.get("paid_by")
                    or item.get("paid_by_id")
                    or item.get("paidBy")
                    or item.get("received_by")
                    or item.get("received_by_id")
                    or item.get("member")
                )
                resolved_member = None
                if isinstance(paid_by_val, dict):
                    paid_by_val = paid_by_val.get("id") or paid_by_val.get("value")
                if paid_by_val:
                    try:
                        p_id = int(paid_by_val)
                        resolved_member = (
                            FamilyMember.objects.filter(
                                id=p_id, family=target_family
                            ).first()
                            or FamilyMember.objects.filter(
                                user_id=p_id, family=target_family
                            ).first()
                            or FamilyMember.objects.filter(id=p_id).first()
                        )
                    except (ValueError, TypeError):
                        pass

                if not resolved_member:
                    user_email = (
                        request.user.email.strip().lower()
                        if getattr(request.user, "email", None)
                        else None
                    )
                    resolved_member = (
                        FamilyMember.objects.filter(family=target_family)
                        .filter(
                            Q(user=request.user)
                            | (Q(email__iexact=user_email) if user_email else Q())
                        )
                        .first()
                    )

                notes_val = (
                    item.get("notes")
                    or item.get("remarks")
                    or item.get("name")
                    or item.get("description")
                    or top_remarks
                )
                name_val = item.get("name") or (
                    category_obj.name if category_obj else "Family Transaction"
                )

                scope_val = (item.get("scope") or "SHARED").upper()
                if scope_val not in ("PERSONAL", "SHARED"):
                    scope_val = "SHARED"

                if scope_val == "PERSONAL" and tx_type == "EXPENSE":
                    user_member_ids = get_user_member_ids(request.user, [target_family.id])
                    if not resolved_member:
                        self_member = FamilyMember.objects.filter(id__in=user_member_ids).first()
                        if not self_member:
                            user_email = (
                                request.user.email.strip().lower()
                                if getattr(request.user, "email", None)
                                else None
                            )
                            self_member = (
                                FamilyMember.objects.filter(family=target_family)
                                .filter(
                                    Q(member_user=request.user)
                                    | (Q(email__iexact=user_email) if user_email else Q())
                                    | Q(user=request.user,  relation="HEAD")
                                )
                                .first()
                            )
                        if self_member:
                            resolved_member = self_member

                if tx_type == "INCOME":
                    income_data = {
                        "family": target_family.id,
                        "name": name_val,
                        "description": notes_val,
                        "amount": amount,
                        "income_date": tx_date,
                        "payment_method": item.get("payment_method") or "CASH",
                        "scope": scope_val,
                        "notes": notes_val,
                        "email": item.get("email") or request.user.email or "",
                    }
                    if category_obj:
                        income_data["category"] = category_obj.id
                    if item.get("user"):
                        income_data["user"] = item.get("user")

                    serializer = FamilyIncomeSerializer(
                        data=income_data, context={"request": request}
                    )
                    serializer.is_valid(raise_exception=True)
                    inc_obj = serializer.save(
                        
                        user=request.user if not item.get("user") else None,
                        email=item.get("email") or request.user.email or ""
)

                    user_display_name = (
                        (inc_obj.user.first_name or inc_obj.user.username)
                        if inc_obj.user
                        else (
                            inc_obj.created_by.first_name or inc_obj.created_by.username
                            if inc_obj.created_by
                            else None
                        )
                    )
                    created_records.append(
                        {
                            "id": inc_obj.id,
                            "family": target_family.id,
                            "user": inc_obj.user_id,
                            "user_name": user_display_name,
                            "email": inc_obj.email
                            or (inc_obj.user.email if inc_obj.user else None),
                            "member": None,
                            "member_name": user_display_name,
                            "paid_by": None,
                            "paid_by_name": user_display_name,
                            "transaction_type": "INCOME",
                            "category": inc_obj.category.name
                            if inc_obj.category
                            else None,
                            "amount": str(inc_obj.amount),
                            "transaction_date": inc_obj.income_date,
                            "transaction_bs_date": inc_obj.income_bs_date,
                            "payment_method": inc_obj.payment_method,
                            "scope": inc_obj.scope or scope_val,
                            "is_private": inc_obj.is_private,
                            "notes": inc_obj.notes,
                            "created_at": inc_obj.created_at,
                        }
                    )
                else:
                    expense_data = {
                        "family": target_family.id,
                        "name": name_val,
                        "description": notes_val,
                        "amount": amount,
                        "expense_date": tx_date,
                        "payment_method": item.get("payment_method") or "CASH",
                        "scope": scope_val,
                        "notes": notes_val,
                    }
                    if category_obj:
                        expense_data["category"] = category_obj.id
                    if resolved_member:
                        expense_data["paid_by"] = resolved_member.id

                    serializer = FamilyExpenseSerializer(
                        data=expense_data, context={"request": request}
                    )
                    serializer.is_valid(raise_exception=True)
                    exp_obj = serializer.save()

                    created_records.append(
                        {
                            "id": exp_obj.id,
                            "family": target_family.id,
                            "member": exp_obj.paid_by_id,
                            "member_name": exp_obj.paid_by.name
                            if exp_obj.paid_by
                            else None,
                            "paid_by": exp_obj.paid_by_id,
                            "paid_by_name": exp_obj.paid_by.name
                            if exp_obj.paid_by
                            else None,
                            "transaction_type": "EXPENSE",
                            "category": exp_obj.category.name
                            if exp_obj.category
                            else None,
                            "amount": str(exp_obj.amount),
                            "transaction_date": exp_obj.expense_date,
                            "transaction_bs_date": exp_obj.expense_bs_date,
                            "payment_method": exp_obj.payment_method,
                            "scope": exp_obj.scope or scope_val,
                            "is_private": exp_obj.is_private,
                            "notes": exp_obj.notes,
                            "created_at": exp_obj.created_at,
                        }
                    )

        return Response(
            created_records
            if len(created_records) > 1
            else (created_records[0] if created_records else "Transaction created"),
            status=status.HTTP_201_CREATED
)

    def patch(self, request, id):
        user_families = get_user_families(request.user)
        user_family_ids = user_families.values_list("id", flat=True)
        user_member_ids = get_user_member_ids(request.user, user_family_ids)
        user_tx_expense_payer_q = get_user_personal_expense_q(
            request.user, user_member_ids
        )
        user_tx_income_receiver_q = get_user_personal_income_q(
            request.user, user_member_ids
        )

        exp = (
            FamilyExpense.objects.filter(id=id, family_id__in=user_family_ids)
            .filter(Q(scope="SHARED") | (Q(scope="PERSONAL") & user_tx_expense_payer_q))
            .first()
        )
        if exp:
            serializer = FamilyExpenseSerializer(
                exp, data=request.data, partial=True, context={"request": request}
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)

        inc = (
            FamilyIncome.objects.filter(id=id, family_id__in=user_family_ids)
            .filter(Q(scope="SHARED") | (Q(scope="PERSONAL") & user_tx_income_receiver_q))
            .first()
        )
        if inc:
            serializer = FamilyIncomeSerializer(
                inc, data=request.data, partial=True, context={"request": request}
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)

        return Response(
            {"detail": "Transaction not found."}, status=status.HTTP_404_NOT_FOUND
        )

    def delete(self, request, id):
        user_families = get_user_families(request.user)
        user_family_ids = user_families.values_list("id", flat=True)
        user_member_ids = get_user_member_ids(request.user, user_family_ids)
        user_tx_expense_payer_q = get_user_personal_expense_q(
            request.user, user_member_ids
        )
        user_tx_income_receiver_q = get_user_personal_income_q(
            request.user, user_member_ids
        )

        exp = (
            FamilyExpense.objects.filter(id=id, family_id__in=user_family_ids)
            .filter(Q(scope="SHARED") | (Q(scope="PERSONAL") & user_tx_expense_payer_q))
            .first()
        )
        if exp:
            exp.delete()
            return Response(status=status.HTTP_200_OK)

        inc = (
            FamilyIncome.objects.filter(id=id, family_id__in=user_family_ids)
            .filter(Q(scope="SHARED") | (Q(scope="PERSONAL") & user_tx_income_receiver_q))
            .first()
        )
        if inc:
            inc.delete()
            return Response(status=status.HTTP_200_OK)

        return Response(
            {"detail": "Transaction not found."}, status=status.HTTP_404_NOT_FOUND
        )


# ---------------------------------------------------------------------------
# Investments
# ---------------------------------------------------------------------------


class FamilyInvestmentView(APIView):
    def get(self, request):
        family_user_ids = get_family_user_ids(request.user)
        user_families = get_user_families(request.user)
        user_family_ids = list(user_families.values_list("id", flat=True))

        family_id = request.query_params.get("family") or request.query_params.get(
            "family_id"
        )
        if family_id:
            try:
                fid = int(family_id)
                if fid in user_family_ids:
                    user_family_ids = [fid]
            except (ValueError, TypeError):
                pass

        # Get all FamilyMember IDs in the user's families
        family_member_ids_in_families = FamilyMember.objects.filter(
            family_id__in=user_family_ids
        ).values_list("id", flat=True)

        if family_id:
            qs = FamilyInvestment.objects.filter(
                user=request.user
            ).filter(
                Q(member__family_id__in=user_family_ids) | Q(member__isnull=True)
            ).distinct()
        else:
            qs = FamilyInvestment.objects.filter(user=request.user).distinct()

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
                fm = FamilyMember.objects.filter(
                    user_id=member_id_int, user=user
                ).first()
                if fm:
                    return fm.id
                return None
            except (ValueError, TypeError):
                return None

        with transaction.atomic():
            for item in items_data:
                data = item.copy() if hasattr(item, "copy") else dict(item)
                if "member" in data:
                    resolved_member = resolve_family_member_id(
                        data["member"], request.user
                    )
                    if resolved_member is not None:
                        data["member"] = resolved_member
                    else:
                        data.pop("member", None)
                if "paid_by" in data:
                    resolved_paid_by = resolve_family_member_id(
                        data["paid_by"], request.user
                    )
                    if resolved_paid_by is not None:
                        data["paid_by"] = resolved_paid_by
                    else:
                        data.pop("paid_by", None)
                serializer = FamilyInvestmentSerializer(data=data)
                serializer.is_valid(raise_exception=True)
                inv = serializer.save(user=request.user, )

                # If option to deduct from salary is enabled, record corresponding expense
                if getattr(inv, "deduct_from_salary", False):
                    target_family = None
                    if inv.member and getattr(inv.member, "family_id", None):
                        target_family = inv.member.family
                    else:
                        target_family = get_user_families(request.user).first()

                    if target_family:
                        cat = FamilyCategory.objects.filter(
                            user=request.user,
                            name__iexact="Investments",
                            type="EXPENSE"
).first()
                        if not cat:
                            cat = FamilyCategory.objects.filter(
                                user=None, name__iexact="Investments", type="EXPENSE"
                            ).first()
                        if not cat:
                            cat = FamilyCategory.objects.create(
                                name="Investments",
                                type="EXPENSE",
                                user=request.user,
                                description="Investment deductions"
)

                        from datetime import date as dt_date

                        exp_date = inv.start_date or dt_date.today()
                        FamilyExpense.objects.create(
                            family=target_family,
                            paid_by=inv.member,
                            name=f"Investment: {inv.name}",
                            description=f"Deducted from salary for investment: {inv.name}",
                            category=cat,
                            amount=inv.invested_amount,
                            expense_date=exp_date,
                            payment_method="SALARY_DEDUCTION",
                            scope="PERSONAL",
                            is_private=inv.is_private,
                            notes=inv.notes
                            or f"Auto-deducted from salary for investment: {inv.name}"
)

                created_investments.append(FamilyInvestmentSerializer(inv).data)

        if is_many:
            return Response(created_investments, status=status.HTTP_201_CREATED)
        return Response(
            created_investments[0] if created_investments else {},
            status=status.HTTP_201_CREATED
)

    def patch(self, request, id):
        try:
            inv = FamilyInvestment.objects.get(id=id, user=request.user)
        except FamilyInvestment.DoesNotExist:
            return Response(
                {"detail": "Investment not found."}, status=status.HTTP_404_NOT_FOUND
            )

        data = (
            request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        )

        def resolve_family_member_id(member_id_val, user):
            if not member_id_val:
                return None
            try:
                member_id_int = int(member_id_val)
                fm = FamilyMember.objects.filter(id=member_id_int, user=user).first()
                if fm:
                    return fm.id
                fm = FamilyMember.objects.filter(
                    user_id=member_id_int, user=user
                ).first()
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


class FamilyInvestmentSellView(APIView):
    """
    Sell/Redeem an existing investment.
    Automatically records proceeds as FamilyIncome so it adds to salary/savings.
    """
    def post(self, request, id):
        try:
            inv = FamilyInvestment.objects.get(id=id, user=request.user)
        except FamilyInvestment.DoesNotExist:
            return Response(
                {"detail": "Investment not found."}, status=status.HTTP_404_NOT_FOUND
            )

        data = request.data
        sale_amount = data.get("sale_amount") or data.get("amount") or inv.current_value or inv.invested_amount
        try:
            sale_amount = float(sale_amount)
        except (ValueError, TypeError):
            sale_amount = float(inv.invested_amount)

        sale_date = data.get("sale_date") or data.get("date") or timezone.now().date()
        notes = data.get("notes") or data.get("remarks") or ""
        record_as_income = data.get("record_as_income", True)

        with transaction.atomic():
            inv.status = "SOLD"
            inv.sale_amount = sale_amount
            inv.sale_date = sale_date
            if notes:
                inv.notes = f"{inv.notes}\n[Sale Notes]: {notes}".strip() if inv.notes else f"[Sale Notes]: {notes}"
            inv.save()

            created_income = None
            if record_as_income:
                target_family = None
                if inv.member and getattr(inv.member, "family_id", None):
                    target_family = inv.member.family
                else:
                    target_family = get_user_families(request.user).first()

                if target_family:
                    cat = FamilyCategory.objects.filter(
                        user=request.user,
                        name__iexact="Investments",
                        type="INCOME",
                    ).first()
                    if not cat:
                        cat = FamilyCategory.objects.filter(
                            user=None, name__iexact="Investments", type="INCOME"
                        ).first()
                    if not cat:
                        cat = FamilyCategory.objects.create(
                            name="Investments",
                            type="INCOME",
                            user=request.user,
                            description="Income from investment returns and sales",
                        )

                    income_scope = "PERSONAL" if inv.is_private else "SHARED"
                    created_income = FamilyIncome.objects.create(
                        family=target_family,
                        user=request.user,
                        email=request.user.email or "",
                        category=cat,
                        name=f"Investment Sale: {inv.name}",
                        description=f"Proceeds from sale of investment '{inv.name}'",
                        amount=sale_amount,
                        income_date=sale_date,
                        payment_method="INVESTMENT_RETURN",
                        scope=income_scope,
                        is_private=inv.is_private,
                        notes=notes or f"Sold investment '{inv.name}' (Invested: Rs {inv.invested_amount}, Sold: Rs {sale_amount})",
                    )

        res_data = FamilyInvestmentSerializer(inv).data
        if created_income:
            res_data["created_income_id"] = created_income.id

        return Response(res_data, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Budget / Savings Goals
# ---------------------------------------------------------------------------


class FamilyBudgetView(APIView):
    def get(self, request):
        family_user_ids = get_family_user_ids(request.user)
        user_families = get_user_families(request.user)
        user_family_ids = list(user_families.values_list("id", flat=True))

        family_id = request.query_params.get("family") or request.query_params.get(
            "family_id"
        )
        if family_id:
            try:
                fid = int(family_id)
                if fid in user_family_ids:
                    user_family_ids = [fid]
            except (ValueError, TypeError):
                pass

        # Get budgets from family members in user's families
        family_member_ids_in_families = FamilyMember.objects.filter(
            family_id__in=user_family_ids
        ).values_list("user_id", flat=True)

        all_user_ids = (
            set(family_member_ids_in_families)
            if family_id
            else (set(family_user_ids) | set(family_member_ids_in_families))
        )
        all_user_ids.add(request.user.id)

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
            defaults=serializer.validated_data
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
        user_families = get_user_families(request.user)
        user_family_ids = list(user_families.values_list("id", flat=True))

        family_id = request.query_params.get("family") or request.query_params.get(
            "family_id"
        )
        if family_id:
            try:
                fid = int(family_id)
                if fid in user_family_ids:
                    user_family_ids = [fid]
                    user_families = user_families.filter(id=fid)
            except (ValueError, TypeError):
                pass

        # Get scope filter from query params: personal, shared, combined (default: combined)
        scope_filter = request.query_params.get("scope", "combined").lower()

        start = request.query_params.get("start") or request.query_params.get(
            "from_date"
        )
        end = request.query_params.get("end") or request.query_params.get("to_date")

        user_member_ids = get_user_member_ids(request.user, user_family_ids)
        user_sum_expense_payer_q = get_user_personal_expense_q(
            request.user, user_member_ids
        )
        user_sum_income_receiver_q = get_user_personal_income_q(
            request.user, user_member_ids
        )

        if scope_filter == "personal":
            # Personal scope: Incomes/Expenses strictly paid/received by the user (regardless of scope)
            family_incomes = (
                FamilyIncome.objects.filter(family_id__in=user_family_ids)
                .filter(user_sum_income_receiver_q)
                .distinct()
            )
            family_expenses = (
                FamilyExpense.objects.filter(family_id__in=user_family_ids)
                .filter(user_sum_expense_payer_q)
                .distinct()
            )
            all_members = FamilyMember.objects.filter(id__in=user_member_ids)
            investments = FamilyInvestment.objects.filter(user=request.user).distinct()
            budgets = FamilyBudget.objects.filter(user=request.user)
        elif scope_filter == "shared":
            # Shared scope: all shared data for user's families
            family_incomes = (
                FamilyIncome.objects.filter(family_id__in=user_family_ids, scope="SHARED")
                .filter(user_sum_income_receiver_q)
                .distinct()
            )
            family_expenses = FamilyExpense.objects.filter(
                family_id__in=user_family_ids, scope="SHARED"
            ).distinct()
            all_members = FamilyMember.objects.filter(
                family_id__in=user_family_ids
            ).distinct()
            investments = FamilyInvestment.objects.filter(user=request.user).distinct()
            family_member_user_ids = FamilyMember.objects.filter(
                family_id__in=user_family_ids
            ).values_list("user_id", flat=True)
            budgets = FamilyBudget.objects.filter(user_id__in=family_member_user_ids)
        else:
            # Combined scope: all data for user's families
            family_incomes = (
                FamilyIncome.objects.filter(family_id__in=user_family_ids)
                .filter(user_sum_income_receiver_q)
                .distinct()
            )
            family_expenses = (
                FamilyExpense.objects.filter(family_id__in=user_family_ids)
                .filter(
                    Q(scope="SHARED") | (Q(scope="PERSONAL") & user_sum_expense_payer_q)
                )
                .distinct()
            )
            all_members = FamilyMember.objects.filter(
                family_id__in=user_family_ids
            ).distinct()
            investments = FamilyInvestment.objects.filter(user=request.user).distinct()
            family_member_user_ids = FamilyMember.objects.filter(
                family_id__in=user_family_ids
            ).values_list("user_id", flat=True)
            budgets = FamilyBudget.objects.filter(user_id__in=family_member_user_ids)

        if start:
            family_expenses = family_expenses.filter(expense_date__gte=start)
            family_incomes = family_incomes.filter(income_date__gte=start)
        if end:
            family_expenses = family_expenses.filter(expense_date__lte=end)
            family_incomes = family_incomes.filter(income_date__lte=end)

        # Personal income for the logged in user is always available for summary
        user_personal_incomes = family_incomes.filter(
            user_sum_income_receiver_q
        ).distinct()
        personal_income_total = (
            user_personal_incomes.aggregate(total=Sum("amount"))["total"] or 0
        )
        income_total = personal_income_total
        expense_total = family_expenses.aggregate(total=Sum("amount"))["total"] or 0

        invested_total = (
            investments.aggregate(total=Sum("invested_amount"))["total"] or 0
        )
        value_total = invested_total
        budget_total = budgets.aggregate(total=Sum("limit_amount"))["total"] or 0

        def _category_totals_income():
            cats = (
                user_personal_incomes.values("category__name")
                .annotate(total=Sum("amount"))
                .order_by("-total")
            )
            return [
                {
                    "category": item["category__name"] or "Uncategorized",
                    "total": item["total"],
                }
                for item in cats
            ]

        def _category_totals_expense():
            cats = (
                family_expenses.values("category__name")
                .annotate(total=Sum("amount"))
                .order_by("-total")
            )
            return [
                {
                    "category": item["category__name"] or "Uncategorized",
                    "total": item["total"],
                }
                for item in cats
            ]

        income_by_category = _category_totals_income()
        expense_by_category = _category_totals_expense()

        member_summaries = []
        for mem in all_members:
            is_self = mem.id in user_member_ids
            mem_personal_exp = (
                family_expenses.filter(paid_by=mem, scope="PERSONAL").aggregate(
                    total=Sum("amount")
                )["total"]
                or 0
            )
            mem_shared_exp = (
                family_expenses.filter(paid_by=mem, scope="SHARED").aggregate(
                    total=Sum("amount")
                )["total"]
                or 0
            )
            # Only include own personal expenses in exp total; for other members only show shared expenses
            exp = (mem_personal_exp if is_self else 0) + mem_shared_exp

            if is_self:
                inc = personal_income_total
                inv_value = (
                    investments.filter(Q(member=mem) | Q(member__isnull=True)).aggregate(
                        total=Sum("invested_amount")
                    )["total"]
                    or 0
                )
            else:
                inc = 0
                inv_value = 0

            tx_count = (
                family_expenses.filter(paid_by=mem, scope="SHARED").count()
                + (family_expenses.filter(paid_by=mem, scope="PERSONAL").count() if is_self else 0)
                + (user_personal_incomes.count() if is_self else 0)
            )

            member_data = {
                "member_id": mem.id,
                "member_name": mem.name,
                "relation": mem.relation,
                "is_self": is_self,
                "expense_total": exp,
                "personal_expense_total": mem_personal_exp if is_self else 0,
                "shared_expense_total": mem_shared_exp,
                "investment_value_total": inv_value,
                "transaction_count": tx_count,
                "income_total": inc,
                "net": inc - exp,
            }
            member_summaries.append(member_data)

        # Unassigned (no member)
        unassigned_exp = (
            family_expenses.filter(paid_by__isnull=True).aggregate(total=Sum("amount"))[
                "total"
            ]
            or 0
        )
        unassigned_count = family_expenses.filter(paid_by__isnull=True).count()
        if unassigned_count > 0 or unassigned_exp > 0:
            unassigned_data = {
                "member_id": None,
                "member_name": "Unassigned",
                "relation": None,
                "is_self": False,
                "expense_total": unassigned_exp,
                "personal_expense_total": 0,
                "shared_expense_total": unassigned_exp,
                "investment_value_total": 0,
                "transaction_count": unassigned_count,
                "income_total": 0,
                "net": -unassigned_exp,
            }
            member_summaries.append(unassigned_data)

        # Monthly income (Personal)
        monthly_income_qs = (
            user_personal_incomes.annotate(month=TruncMonth("income_date"))
            .values("month")
            .annotate(total=Sum("amount"))
            .order_by("-month")[:6]
        )
        monthly_income = [
            {
                "month": item["month"].strftime("%Y-%m") if item["month"] else None,
                "total": item["total"],
            }
            for item in monthly_income_qs
            if item["month"]
        ]

        # Monthly expense
        monthly_expense_qs = (
            family_expenses.annotate(month=TruncMonth("expense_date"))
            .values("month")
            .annotate(total=Sum("amount"))
            .order_by("-month")[:6]
        )
        monthly_expense = [
            {
                "month": item["month"].strftime("%Y-%m") if item["month"] else None,
                "total": item["total"],
            }
            for item in monthly_expense_qs
            if item["month"]
        ]

        # Monthly investment
        monthly_investment_qs = (
            investments.annotate(month=TruncMonth("start_date"))
            .values("month")
            .annotate(total=Sum("invested_amount"))
            .order_by("-month")[:12]
        )
        monthly_investment = [
            {
                "month": item["month"].strftime("%Y-%m") if item["month"] else None,
                "total": item["total"],
            }
            for item in monthly_investment_qs
            if item["month"]
        ]

        if scope_filter == "personal":
            personal_expense_total = (
                family_expenses.filter(scope="PERSONAL").aggregate(
                    total=Sum("amount")
                )["total"]
                or 0
            )
            shared_expense_total = (
                family_expenses.filter(scope="SHARED").aggregate(
                    total=Sum("amount")
                )["total"]
                or 0
            )
            shared_income_total = 0
        elif scope_filter == "shared":
            personal_expense_total = 0
            shared_expense_total = expense_total
            shared_income_total = 0
        else:
            personal_expense_total = (
                family_expenses.filter(user_sum_expense_payer_q, scope="PERSONAL").aggregate(
                    total=Sum("amount")
                )["total"]
                or 0
            )
            shared_expense_total = (
                family_expenses.filter(scope="SHARED").aggregate(total=Sum("amount"))[
                    "total"
                ]
                or 0
            )
            shared_income_total = 0

        # Build recent transactions representation for backwards compatibility
        recent_tx_list = []
        for exp in family_expenses.select_related("paid_by", "category").order_by(
            "-expense_date"
        )[:5]:
            recent_tx_list.append(
                {
                    "id": exp.id,
                    "member": exp.paid_by_id,
                    "member_name": exp.paid_by.name if exp.paid_by else None,
                    "paid_by": exp.paid_by_id,
                    "paid_by_name": exp.paid_by.name if exp.paid_by else None,
                    "transaction_type": "EXPENSE",
                    "category": exp.category.name if exp.category else None,
                    "amount": str(exp.amount),
                    "transaction_date": exp.expense_date,
                    "transaction_bs_date": exp.expense_bs_date,
                    "payment_method": exp.payment_method,
                    "scope": exp.scope or "SHARED",
                    "is_private": exp.is_private,
                    "notes": exp.notes or exp.description or exp.name,
                    "created_at": exp.created_at,
                }
            )

        for inc in user_personal_incomes.select_related(
            "category", "family", "user"
        ).order_by("-income_date")[:5]:
            user_display_name = (
                (inc.user.first_name or inc.user.username)
                if inc.user
                else (
                    inc.created_by.first_name or inc.created_by.username
                    if inc.created_by
                    else None
                )
            )
            recent_tx_list.append(
                {
                    "id": inc.id,
                    "user": inc.user_id,
                    "user_name": user_display_name,
                    "email": inc.email or (inc.user.email if inc.user else None),
                    "member": None,
                    "member_name": user_display_name,
                    "paid_by": None,
                    "paid_by_name": user_display_name,
                    "transaction_type": "INCOME",
                    "category": inc.category.name if inc.category else None,
                    "amount": str(inc.amount),
                    "transaction_date": inc.income_date,
                    "transaction_bs_date": inc.income_bs_date,
                    "payment_method": inc.payment_method,
                    "scope": inc.scope or "SHARED",
                    "is_private": inc.is_private,
                    "notes": inc.notes or inc.description or inc.name,
                    "created_at": inc.created_at,
                }
            )
        recent_tx_list.sort(
            key=lambda x: (
                str(x.get("transaction_date") or ""),
                str(x.get("created_at") or "")
),
            reverse=True
)
        recent_tx_list = recent_tx_list[:5]

        if scope_filter == "combined":
            data = {
                "member_count": all_members.count(),
                "expense_total": expense_total,
                "personal_expense_total": personal_expense_total,
                "shared_expense_total": shared_expense_total,
                "expense_by_category": expense_by_category,
                "member_summaries": member_summaries,
                "invested_total": invested_total,
                "investment_value_total": value_total,
                "investment_gain_loss": value_total - invested_total,
                "budget_total": budget_total,
                "recent_transactions": [
                    tx for tx in recent_tx_list if tx.get("transaction_type") == "EXPENSE"
                ],
                "recent_family_expenses": FamilyExpenseSerializer(
                    family_expenses.order_by("-expense_date")[:5],
                    many=True,
                    context={"request": request}
).data,
                "recent_family_incomes": [],
                "monthly_expense": monthly_expense,
                "monthly_investment": monthly_investment,
            }
            return Response(data, status=status.HTTP_200_OK)

        data = {
            "member_count": all_members.count(),
            "income_total": income_total,
            "personal_income_total": personal_income_total,
            "shared_income_total": shared_income_total,
            "expense_total": expense_total,
            "personal_expense_total": personal_expense_total,
            "shared_expense_total": shared_expense_total,
            "net_savings": personal_income_total - expense_total,
            "income_by_category": income_by_category,
            "expense_by_category": expense_by_category,
            "member_summaries": member_summaries,
            "invested_total": invested_total,
            "investment_value_total": value_total,
            "investment_gain_loss": value_total - invested_total,
            "budget_total": budget_total,
            "recent_transactions": recent_tx_list,
            "recent_family_expenses": FamilyExpenseSerializer(
                family_expenses.order_by("-expense_date")[:5],
                many=True,
                context={"request": request}
).data,
            "recent_family_incomes": FamilyIncomeSerializer(
                user_personal_incomes.order_by("-income_date")[:5],
                many=True,
                context={"request": request}
).data,
            "monthly_income": monthly_income,
            "monthly_expense": monthly_expense,
            "monthly_investment": monthly_investment,
        }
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
            step_logs=logs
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
                re.IGNORECASE
)
            extracted_date = date_match.group(1).strip() if date_match else ""
            if not extracted_date:
                sec_match = re.search(
                    r"([0-9]{4}[-/\.][0-9]{1,2}[-/\.][0-9]{1,2}|[०-९]{4}[-/\.][०-९]{1,2}[-/\.][०-९]{1,2})",
                    html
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
                    "Particulars"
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
                            lang=lang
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
                ]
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
        np_log = (
            KalimatiScrapeLog.objects.filter(lang="np", created_at__date=today)
            .order_by("-created_at")
            .first()
        )
        en_log = (
            KalimatiScrapeLog.objects.filter(lang="en", created_at__date=today)
            .order_by("-created_at")
            .first()
        )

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
                status=status.HTTP_403_FORBIDDEN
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


class FamilyLiabilityView(APIView):
    def get(self, request):
        user_families = get_user_families(request.user)
        user_family_ids = list(user_families.values_list("id", flat=True))

        family_id = request.query_params.get("family") or request.query_params.get("family_id")
        if family_id:
            try:
                fid = int(family_id)
                if fid in user_family_ids:
                    user_family_ids = [fid]
            except (ValueError, TypeError):
                pass

        if family_id:
            qs = FamilyLiability.objects.filter(
                user=request.user
            ).filter(
                Q(family_id__in=user_family_ids) | Q(family__isnull=True)
            ).distinct()
        else:
            qs = FamilyLiability.objects.filter(user=request.user).distinct()
            
        return Response(
            FamilyLiabilitySerializer(qs, many=True).data, status=status.HTTP_200_OK
        )

    def post(self, request):
        is_many = isinstance(request.data, list)
        items_data = request.data if is_many else [request.data]

        created_liabilities = []
        with transaction.atomic():
            for item in items_data:
                data = item.copy() if hasattr(item, "copy") else dict(item)
                serializer = FamilyLiabilitySerializer(data=data)
                serializer.is_valid(raise_exception=True)
                liab = serializer.save(user=request.user)
                created_liabilities.append(FamilyLiabilitySerializer(liab).data)

        if is_many:
            return Response(created_liabilities, status=status.HTTP_201_CREATED)
        return Response(created_liabilities[0], status=status.HTTP_201_CREATED)

    def put(self, request, id):
        try:
            liability = FamilyLiability.objects.get(id=id, user=request.user)
        except FamilyLiability.DoesNotExist:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        serializer = FamilyLiabilitySerializer(liability, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, id):
        try:
            liability = FamilyLiability.objects.get(id=id, user=request.user)
        except FamilyLiability.DoesNotExist:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        serializer = FamilyLiabilitySerializer(liability, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        try:
            liability = FamilyLiability.objects.get(id=id, user=request.user)
        except FamilyLiability.DoesNotExist:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)
        liability.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

class FamilyLiabilityPaymentView(APIView):
    def get(self, request, liability_id, payment_id=None):
        try:
            liability = FamilyLiability.objects.get(id=liability_id, user=request.user)
        except FamilyLiability.DoesNotExist:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)
            
        if payment_id:
            try:
                payment = FamilyLiabilityPayment.objects.get(id=payment_id, liability=liability)
                return Response(FamilyLiabilityPaymentSerializer(payment).data)
            except FamilyLiabilityPayment.DoesNotExist:
                return Response({"error": "Payment not found"}, status=status.HTTP_404_NOT_FOUND)

        payments = FamilyLiabilityPayment.objects.filter(liability=liability)
        return Response(FamilyLiabilityPaymentSerializer(payments, many=True).data)

    def post(self, request, liability_id, payment_id=None):
        try:
            liability = FamilyLiability.objects.get(id=liability_id, user=request.user)
        except FamilyLiability.DoesNotExist:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)
            
        data = request.data.copy()
        data["liability"] = liability.id
        serializer = FamilyLiabilityPaymentSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        serializer.save(liability=liability)
        
        # Trigger update of liability status
        liability.update_status()
        liability.save(update_fields=["status"])
        
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def patch(self, request, liability_id, payment_id):
        try:
            liability = FamilyLiability.objects.get(id=liability_id, user=request.user)
        except FamilyLiability.DoesNotExist:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)
            
        try:
            payment = FamilyLiabilityPayment.objects.get(id=payment_id, liability=liability)
        except FamilyLiabilityPayment.DoesNotExist:
            return Response({"error": "Payment not found"}, status=status.HTTP_404_NOT_FOUND)
            
        data = request.data.copy()
        serializer = FamilyLiabilityPaymentSerializer(payment, data=data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        
        liability.update_status()
        liability.save(update_fields=["status"])
        
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, liability_id, payment_id):
        try:
            liability = FamilyLiability.objects.get(id=liability_id, user=request.user)
        except FamilyLiability.DoesNotExist:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)
            
        try:
            payment = FamilyLiabilityPayment.objects.get(id=payment_id, liability=liability)
        except FamilyLiabilityPayment.DoesNotExist:
            return Response({"error": "Payment not found"}, status=status.HTTP_404_NOT_FOUND)
            
        payment.delete()
        
        liability.update_status()
        liability.save(update_fields=["status"])
        
        return Response(status=status.HTTP_200_OK)
