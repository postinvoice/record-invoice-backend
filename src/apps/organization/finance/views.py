from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import Q, Sum, Count

from apps.account.models import get_active_organization, Organization
from apps.organization.finance.models import (
    Party,
    LiabilityCategory,
    Liability,
    LiabilityPayment,
    AssetCategory,
    FixedAsset,
    AssetDepreciation,
)
from apps.organization.finance.serializers import (
    PartySerializer,
    LiabilityCategorySerializer,
    LiabilitySerializer,
    LiabilityPaymentSerializer,
    AssetCategorySerializer,
    FixedAssetSerializer,
    AssetDepreciationSerializer,
)


def _get_user_organization(user, request=None):
    org = get_active_organization(user, request=request)
    if not org:
        org = Organization.objects.filter(user=user).first()
    return org


# ---------------------------------------------------------------------------
# Party
# ---------------------------------------------------------------------------

class PartyView(APIView):
    def post(self, request):
        if request.data.get("type", None) is None:
            raise ValidationError("Type is required")

        if request.data["type"] == "customer":
            request.data["is_customer"] = False
        if request.data["type"] == "supplier":
            request.data["is_supplier"] = False
        if request.data["type"] == "bank":
            request.data["is_bank"] = False

        active_org = _get_user_organization(request.user, request=request)
        serializer = PartySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save(user=request.user, organization=active_org)
        except IntegrityError:
            return Response(
                {"message": "Already Registered"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def get(self, request):
        active_org = get_active_organization(request.user, request=request)
        if active_org:
            queryset = Party.objects.filter(organization=active_org)
        else:
            queryset = Party.objects.filter(user=request.user)
        serializer = PartySerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, id):
        active_org = get_active_organization(request.user, request=request)
        try:
            if active_org:
                party = Party.objects.get(id=id, organization=active_org)
            else:
                party = Party.objects.get(id=id, user=request.user)
        except Party.DoesNotExist:
            return Response({"detail": "Party not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = PartySerializer(party, request.data, partial=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        if id is None:
            raise ValidationError("Id is required")
        active_org = get_active_organization(request.user, request=request)
        try:
            if active_org:
                party = Party.objects.get(id=id, organization=active_org)
            else:
                party = Party.objects.get(id=id, user=request.user)
        except Party.DoesNotExist:
            return Response({"detail": "Party not found."}, status=status.HTTP_404_NOT_FOUND)
        party.delete()
        return Response(status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Liability Category
# ---------------------------------------------------------------------------

class LiabilityCategoryView(APIView):
    """CRUD for user-owned liability categories."""

    def get(self, request):
        active_org = get_active_organization(request.user, request=request)
        if active_org:
            qs = LiabilityCategory.objects.filter(organization=active_org)
        else:
            qs = LiabilityCategory.objects.filter(user=request.user)
        return Response(
            LiabilityCategorySerializer(qs, many=True).data,
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        active_org = _get_user_organization(request.user)
        serializer = LiabilityCategorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save(user=request.user, organization=active_org)
        except IntegrityError:
            return Response(
                {"detail": "A category with this name already exists."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        active_org = get_active_organization(request.user, request=request)
        try:
            if active_org:
                category = LiabilityCategory.objects.get(id=id, organization=active_org)
            else:
                category = LiabilityCategory.objects.get(id=id, user=request.user)
        except LiabilityCategory.DoesNotExist:
            return Response({"detail": "Category not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = LiabilityCategorySerializer(category, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        active_org = get_active_organization(request.user, request=request)
        try:
            if active_org:
                category = LiabilityCategory.objects.get(id=id, organization=active_org)
            else:
                category = LiabilityCategory.objects.get(id=id, user=request.user)
        except LiabilityCategory.DoesNotExist:
            return Response({"detail": "Category not found."}, status=status.HTTP_404_NOT_FOUND)
        category.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Liability (Loan)
# ---------------------------------------------------------------------------

class LiabilityView(APIView):
    """CRUD for liabilities/loans."""

    def _get_queryset(self, request):
        active_org = get_active_organization(request.user, request=request)
        if active_org:
            qs = Liability.objects.select_related("category", "party").filter(organization=active_org)
        else:
            qs = Liability.objects.select_related("category", "party").filter(user=request.user)

        # Filters
        liability_type = request.query_params.get("type")
        cat_id = request.query_params.get("category")
        status_filter = request.query_params.get("status")
        from_date = request.query_params.get("from_date")
        to_date = request.query_params.get("to_date")
        if liability_type:
            qs = qs.filter(liability_type=liability_type)
        if cat_id:
            qs = qs.filter(category_id=cat_id)
        if status_filter:
            qs = qs.filter(status=status_filter)
        if from_date:
            qs = qs.filter(Q(start_date__gte=from_date) | (Q(start_date__isnull=True) & Q(created_at__date__gte=from_date)))
        if to_date:
            qs = qs.filter(Q(start_date__lte=to_date) | (Q(start_date__isnull=True) & Q(created_at__date__lte=to_date)))
        return qs, active_org

    def get(self, request, id=None):
        qs, _ = self._get_queryset(request)
        if id:
            try:
                obj = qs.get(id=id)
            except Liability.DoesNotExist:
                return Response({"detail": "Liability not found."}, status=status.HTTP_404_NOT_FOUND)
            return Response(LiabilitySerializer(obj).data, status=status.HTTP_200_OK)
        return Response(LiabilitySerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        active_org = _get_user_organization(request.user)
        serializer = LiabilitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save(user=request.user, organization=active_org)
        instance.update_status()
        instance.save(update_fields=["status"])
        return Response(LiabilitySerializer(instance).data, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        qs, _ = self._get_queryset(request)
        try:
            obj = qs.get(id=id)
        except Liability.DoesNotExist:
            return Response({"detail": "Liability not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = LiabilitySerializer(obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        instance.update_status()
        instance.save(update_fields=["status"])
        return Response(LiabilitySerializer(instance).data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        qs, _ = self._get_queryset(request)
        try:
            obj = qs.get(id=id)
        except Liability.DoesNotExist:
            return Response({"detail": "Liability not found."}, status=status.HTTP_404_NOT_FOUND)
        obj.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Liability Payments
# ---------------------------------------------------------------------------

class LiabilityPaymentView(APIView):
    """Record and list payments for a specific liability."""

    def _get_liability(self, request, liability_id):
        active_org = get_active_organization(request.user, request=request)
        try:
            if active_org:
                return Liability.objects.get(id=liability_id, organization=active_org)
            return Liability.objects.get(id=liability_id, user=request.user)
        except Liability.DoesNotExist:
            return None

    def get(self, request, liability_id):
        liability = self._get_liability(request, liability_id)
        if not liability:
            return Response({"detail": "Liability not found."}, status=status.HTTP_404_NOT_FOUND)
        payments = liability.payments.order_by("-payment_date")
        return Response(
            LiabilityPaymentSerializer(payments, many=True).data,
            status=status.HTTP_200_OK,
        )

    def post(self, request, liability_id):
        liability = self._get_liability(request, liability_id)
        if not liability:
            return Response({"detail": "Liability not found."}, status=status.HTTP_404_NOT_FOUND)

        data = {**request.data, "liability": liability.id}
        serializer = LiabilityPaymentSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        # Guard: cannot pay more than outstanding
        from decimal import Decimal
        amount = Decimal(str(request.data.get("amount", 0)))
        if amount <= 0:
            return Response(
                {"detail": "Payment amount must be greater than zero."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if amount > liability.outstanding_balance:
            return Response(
                {
                    "detail": "Payment exceeds outstanding balance.",
                    "outstanding_balance": str(liability.outstanding_balance),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        payment = serializer.save()
        # Auto-update liability status after payment
        liability.update_status()
        liability.save(update_fields=["status"])

        return Response(
            {
                "payment": LiabilityPaymentSerializer(payment).data,
                "liability": LiabilitySerializer(liability).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def put(self, request, liability_id, payment_id):
        liability = self._get_liability(request, liability_id)
        if not liability:
            return Response({"detail": "Liability not found."}, status=status.HTTP_404_NOT_FOUND)
        
        try:
            payment = LiabilityPayment.objects.get(id=payment_id, liability=liability)
        except LiabilityPayment.DoesNotExist:
            return Response({"detail": "Payment not found."}, status=status.HTTP_404_NOT_FOUND)

        data = {**request.data, "liability": liability.id}
        serializer = LiabilityPaymentSerializer(payment, data=data, partial=True)
        serializer.is_valid(raise_exception=True)

        # Recalculate if amount changes, but be careful with outstanding
        from decimal import Decimal
        new_amount_str = request.data.get("amount")
        if new_amount_str is not None:
            new_amount = Decimal(str(new_amount_str))
            if new_amount <= 0:
                return Response(
                    {"detail": "Payment amount must be greater than zero."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            
            # The outstanding balance would be: current_outstanding + old_payment_amount - new_payment_amount
            # But the liability outstanding_balance might not be fully accurate until we save and update.
            # We can rely on `liability.outstanding_balance` and diff:
            diff = new_amount - payment.amount
            if diff > liability.outstanding_balance:
                return Response(
                    {
                        "detail": "Updated payment exceeds outstanding balance.",
                        "outstanding_balance": str(liability.outstanding_balance),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        updated_payment = serializer.save()
        liability.update_status()
        liability.save(update_fields=["status"])

        return Response(
            {
                "payment": LiabilityPaymentSerializer(updated_payment).data,
                "liability": LiabilitySerializer(liability).data,
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request, liability_id, payment_id):
        liability = self._get_liability(request, liability_id)
        if not liability:
            return Response({"detail": "Liability not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            payment = LiabilityPayment.objects.get(id=payment_id, liability=liability)
        except LiabilityPayment.DoesNotExist:
            return Response({"detail": "Payment not found."}, status=status.HTTP_404_NOT_FOUND)
        payment.delete()
        liability.update_status()
        liability.save(update_fields=["status"])
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Liability Interest Breakdown
# ---------------------------------------------------------------------------

class LiabilityInterestView(APIView):
    """Returns a detailed interest breakdown for a specific liability."""

    def get(self, request, liability_id):
        active_org = get_active_organization(request.user, request=request)
        try:
            if active_org:
                liability = Liability.objects.get(id=liability_id, organization=active_org)
            else:
                liability = Liability.objects.get(id=liability_id, user=request.user)
        except Liability.DoesNotExist:
            return Response({"detail": "Liability not found."}, status=status.HTTP_404_NOT_FOUND)

        return Response(
            {
                "id": liability.id,
                "name": liability.name,
                "principal_amount": str(liability.principal_amount),
                "interest_rate": str(liability.interest_rate),
                "interest_type": liability.interest_type,
                "interest_period": liability.interest_period,
                "start_date": liability.start_date,
                "due_date": liability.due_date,
                "total_paid": str(liability.total_paid),
                "accrued_interest": str(liability.accrued_interest),
                "outstanding_balance": str(liability.outstanding_balance),
                "total_owed": str(liability.principal_amount + liability.accrued_interest),
                "status": liability.status,
            },
            status=status.HTTP_200_OK,
        )


# ---------------------------------------------------------------------------
# Fixed Asset Category Views
# ---------------------------------------------------------------------------


def ensure_default_asset_categories(user, organization=None):
    from decimal import Decimal
    defaults = [
        {
            "name": "Computers & IT Equipment",
            "code": "IT-COMP",
            "description": "Computers, laptops, servers, networking, and IT infrastructure.",
            "color": "#1E88E5",
            "depreciation_method": "straight_line",
            "default_useful_life_years": 3,
            "default_depreciation_rate": Decimal("33.3333"),
        },
        {
            "name": "Office Furniture & Fixtures",
            "code": "FURN-FIX",
            "description": "Desks, chairs, tables, cabinets, and office fixtures.",
            "color": "#8E24AA",
            "depreciation_method": "straight_line",
            "default_useful_life_years": 5,
            "default_depreciation_rate": Decimal("20.0000"),
        },
        {
            "name": "Vehicles & Automobiles",
            "code": "VEHICLES",
            "description": "Motor vehicles, delivery vans, motorbikes, and trucks.",
            "color": "#FB8C00",
            "depreciation_method": "reducing_balance",
            "default_useful_life_years": 5,
            "default_depreciation_rate": Decimal("20.0000"),
        },
        {
            "name": "Machinery & Heavy Equipment",
            "code": "MACH-EQP",
            "description": "Industrial machinery, plant equipment, generators, and tools.",
            "color": "#43A047",
            "depreciation_method": "straight_line",
            "default_useful_life_years": 7,
            "default_depreciation_rate": Decimal("14.2857"),
        },
        {
            "name": "Buildings & Real Estate",
            "code": "BUILDING",
            "description": "Office buildings, warehouses, factories, and real estate properties.",
            "color": "#6D4C41",
            "depreciation_method": "straight_line",
            "default_useful_life_years": 20,
            "default_depreciation_rate": Decimal("5.0000"),
        },
        {
            "name": "Other Fixed Assets",
            "code": "OTHER",
            "description": "General fixed assets and miscellaneous capital property.",
            "color": "#757575",
            "depreciation_method": "straight_line",
            "default_useful_life_years": 5,
            "default_depreciation_rate": Decimal("20.0000"),
        },
    ]
    for cat in defaults:
        AssetCategory.objects.get_or_create(
            organization=organization,
            user=user if not organization else None,
            name=cat["name"],
            defaults=cat,
        )


class AssetCategoryView(APIView):
    """CRUD for organization asset categories."""

    def get(self, request, id=None):
        active_org = get_active_organization(request.user, request=request)
        if id is not None:
            try:
                if active_org:
                    cat = AssetCategory.objects.get(id=id, organization=active_org)
                else:
                    cat = AssetCategory.objects.get(id=id, user=request.user)
            except AssetCategory.DoesNotExist:
                return Response({"detail": "Asset Category not found."}, status=status.HTTP_404_NOT_FOUND)
            return Response(AssetCategorySerializer(cat).data, status=status.HTTP_200_OK)

        if active_org:
            qs = AssetCategory.objects.filter(organization=active_org)
            if not qs.exists():
                ensure_default_asset_categories(request.user, active_org)
                qs = AssetCategory.objects.filter(organization=active_org)
        else:
            qs = AssetCategory.objects.filter(user=request.user)
            if not qs.exists():
                ensure_default_asset_categories(request.user, None)
                qs = AssetCategory.objects.filter(user=request.user)
        return Response(AssetCategorySerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        active_org = _get_user_organization(request.user, request=request)
        serializer = AssetCategorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            cat = serializer.save(user=request.user, organization=active_org)
        except IntegrityError:
            return Response(
                {"message": "An asset category with this name already exists in the organization."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(AssetCategorySerializer(cat).data, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        active_org = get_active_organization(request.user, request=request)
        try:
            if active_org:
                cat = AssetCategory.objects.get(id=id, organization=active_org)
            else:
                cat = AssetCategory.objects.get(id=id, user=request.user)
        except AssetCategory.DoesNotExist:
            return Response({"detail": "Asset Category not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = AssetCategorySerializer(cat, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        active_org = get_active_organization(request.user, request=request)
        try:
            if active_org:
                cat = AssetCategory.objects.get(id=id, organization=active_org)
            else:
                cat = AssetCategory.objects.get(id=id, user=request.user)
        except AssetCategory.DoesNotExist:
            return Response({"detail": "Asset Category not found."}, status=status.HTTP_404_NOT_FOUND)
        cat.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Fixed Asset Views
# ---------------------------------------------------------------------------

class FixedAssetView(APIView):
    """List & Create Fixed Assets for the active organization."""

    def get(self, request):
        active_org = get_active_organization(request.user, request=request)
        if active_org:
            qs = FixedAsset.objects.filter(organization=active_org)
        else:
            qs = FixedAsset.objects.filter(user=request.user)

        # Filters
        category_id = request.query_params.get("category")
        if category_id:
            qs = qs.filter(category_id=category_id)

        asset_status = request.query_params.get("status")
        if asset_status:
            qs = qs.filter(status=asset_status)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(asset_code__icontains=search)
                | Q(serial_number__icontains=search)
                | Q(location__icontains=search)
                | Q(assigned_to__icontains=search)
            )

        serializer = FixedAssetSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        active_org = _get_user_organization(request.user, request=request)
        serializer = FixedAssetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        asset = serializer.save(user=request.user, organization=active_org)
        return Response(FixedAssetSerializer(asset).data, status=status.HTTP_201_CREATED)


class FixedAssetDetailView(APIView):
    """Retrieve, update or delete a specific Fixed Asset."""

    def _get_asset(self, request, id):
        active_org = get_active_organization(request.user, request=request)
        try:
            if active_org:
                return FixedAsset.objects.get(id=id, organization=active_org)
            return FixedAsset.objects.get(id=id, user=request.user)
        except FixedAsset.DoesNotExist:
            return None

    def get(self, request, id):
        asset = self._get_asset(request, id)
        if not asset:
            return Response({"detail": "Fixed Asset not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(FixedAssetSerializer(asset).data, status=status.HTTP_200_OK)

    def patch(self, request, id):
        asset = self._get_asset(request, id)
        if not asset:
            return Response({"detail": "Fixed Asset not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = FixedAssetSerializer(asset, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(FixedAssetSerializer(asset).data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        asset = self._get_asset(request, id)
        if not asset:
            return Response({"detail": "Fixed Asset not found."}, status=status.HTTP_404_NOT_FOUND)
        asset.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Fixed Asset Depreciation Log View
# ---------------------------------------------------------------------------

class FixedAssetDepreciationView(APIView):
    """Manage periodic depreciation logs for a specific Fixed Asset."""

    def _get_asset(self, request, asset_id):
        active_org = get_active_organization(request.user, request=request)
        try:
            if active_org:
                return FixedAsset.objects.get(id=asset_id, organization=active_org)
            return FixedAsset.objects.get(id=asset_id, user=request.user)
        except FixedAsset.DoesNotExist:
            return None

    def get(self, request, asset_id):
        asset = self._get_asset(request, asset_id)
        if not asset:
            return Response({"detail": "Fixed Asset not found."}, status=status.HTTP_404_NOT_FOUND)

        depreciations = asset.depreciations.all().order_by("-period_date")
        return Response(AssetDepreciationSerializer(depreciations, many=True).data, status=status.HTTP_200_OK)

    def post(self, request, asset_id):
        asset = self._get_asset(request, asset_id)
        if not asset:
            return Response({"detail": "Fixed Asset not found."}, status=status.HTTP_404_NOT_FOUND)

        data = {**request.data, "asset": asset.id}
        serializer = AssetDepreciationSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        depreciation_amount = serializer.validated_data["depreciation_amount"]
        prev_accum = asset.depreciations.aggregate(total=Sum("depreciation_amount"))["total"] or 0
        new_accum = prev_accum + depreciation_amount
        book_value_after = max(asset.salvage_value, asset.purchase_cost - new_accum)

        dep = serializer.save(
            accumulated_depreciation=new_accum,
            book_value_after=book_value_after,
        )

        return Response(
            {
                "depreciation": AssetDepreciationSerializer(dep).data,
                "asset": FixedAssetSerializer(asset).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def delete(self, request, asset_id, dep_id):
        asset = self._get_asset(request, asset_id)
        if not asset:
            return Response({"detail": "Fixed Asset not found."}, status=status.HTTP_404_NOT_FOUND)

        try:
            dep = AssetDepreciation.objects.get(id=dep_id, asset=asset)
        except AssetDepreciation.DoesNotExist:
            return Response({"detail": "Depreciation log not found."}, status=status.HTTP_404_NOT_FOUND)

        dep.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Fixed Asset Summary View
# ---------------------------------------------------------------------------

class FixedAssetSummaryView(APIView):
    """Aggregate financial summary of Fixed Assets for the organization."""

    def get(self, request):
        active_org = get_active_organization(request.user, request=request)
        if active_org:
            assets = FixedAsset.objects.filter(organization=active_org)
        else:
            assets = FixedAsset.objects.filter(user=request.user)

        total_assets_count = assets.count()
        total_original_cost = assets.aggregate(total=Sum("purchase_cost"))["total"] or 0
        
        # Aggregate calculated net book values and accumulated depreciation
        total_accumulated_depreciation = sum(a.accumulated_depreciation for a in assets)
        total_net_book_value = sum(a.current_book_value for a in assets)

        # Status counts
        status_counts = list(assets.values("status").annotate(count=Count("id")))

        # Category breakdown
        category_breakdown = []
        if active_org:
            categories = AssetCategory.objects.filter(organization=active_org)
        else:
            categories = AssetCategory.objects.filter(user=request.user)

        for cat in categories:
            cat_assets = assets.filter(category=cat)
            cat_cost = cat_assets.aggregate(total=Sum("purchase_cost"))["total"] or 0
            cat_book_val = sum(a.current_book_value for a in cat_assets)
            category_breakdown.append(
                {
                    "category_id": cat.id,
                    "category_name": cat.name,
                    "color": cat.color,
                    "count": cat_assets.count(),
                    "total_cost": cat_cost,
                    "total_book_value": cat_book_val,
                }
            )

        # Assets without category
        uncategorized_assets = assets.filter(category__isnull=True)
        if uncategorized_assets.exists():
            category_breakdown.append(
                {
                    "category_id": None,
                    "category_name": "Uncategorized",
                    "color": "#9E9E9E",
                    "count": uncategorized_assets.count(),
                    "total_cost": uncategorized_assets.aggregate(total=Sum("purchase_cost"))["total"] or 0,
                    "total_book_value": sum(a.current_book_value for a in uncategorized_assets),
                }
            )

        data = {
            "total_assets_count": total_assets_count,
            "total_original_cost": total_original_cost,
            "total_accumulated_depreciation": total_accumulated_depreciation,
            "total_net_book_value": total_net_book_value,
            "status_breakdown": status_counts,
            "category_breakdown": category_breakdown,
        }
        return Response(data, status=status.HTTP_200_OK)

