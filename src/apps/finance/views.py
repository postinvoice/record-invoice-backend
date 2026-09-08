from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import Q

from apps.account.models import get_active_organization, Organization
from apps.finance.models import Party, LiabilityCategory, Liability, LiabilityPayment
from apps.finance.serializers import (
    PartySerializer,
    LiabilityCategorySerializer,
    LiabilitySerializer,
    LiabilityPaymentSerializer,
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

        active_port = _get_user_organization(request.user, request=request)
        serializer = PartySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save(user=request.user, organization=active_port)
        except IntegrityError:
            return Response(
                {"message": "Already Registered"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def get(self, request):
        active_port = get_active_organization(request.user, request=request)
        queryset = Party.objects.filter(user=request.user)
        if active_port:
            queryset = queryset.filter(Q(organization=active_port) | Q(organization__isnull=True))
        serializer = PartySerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, id):
        active_port = get_active_organization(request.user, request=request)
        try:
            if active_port:
                party = Party.objects.get(Q(id=id, user=request.user) & (Q(organization=active_port) | Q(organization__isnull=True)))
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
        active_port = get_active_organization(request.user, request=request)
        try:
            if active_port:
                party = Party.objects.get(Q(id=id, user=request.user) & (Q(organization=active_port) | Q(organization__isnull=True)))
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
        active_port = get_active_organization(request.user, request=request)
        qs = LiabilityCategory.objects.filter(user=request.user)
        if active_port:
            qs = qs.filter(Q(organization=active_port) | Q(organization__isnull=True))
        return Response(
            LiabilityCategorySerializer(qs, many=True).data,
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        active_port = _get_user_organization(request.user)
        serializer = LiabilityCategorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save(user=request.user, organization=active_port)
        except IntegrityError:
            return Response(
                {"detail": "A category with this name already exists."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def patch(self, request, id):
        active_port = get_active_organization(request.user, request=request)
        try:
            if active_port:
                category = LiabilityCategory.objects.get(Q(id=id, user=request.user) & (Q(organization=active_port) | Q(organization__isnull=True)))
            else:
                category = LiabilityCategory.objects.get(id=id, user=request.user)
        except LiabilityCategory.DoesNotExist:
            return Response({"detail": "Category not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = LiabilityCategorySerializer(category, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        active_port = get_active_organization(request.user, request=request)
        try:
            if active_port:
                category = LiabilityCategory.objects.get(Q(id=id, user=request.user) & (Q(organization=active_port) | Q(organization__isnull=True)))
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
        active_port = get_active_organization(request.user, request=request)
        qs = Liability.objects.select_related("category", "party").filter(user=request.user)
        if active_port:
            qs = qs.filter(Q(organization=active_port) | Q(organization__isnull=True))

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
        return qs, active_port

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
        active_port = _get_user_organization(request.user)
        serializer = LiabilitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save(user=request.user, organization=active_port)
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
        active_port = get_active_organization(request.user, request=request)
        try:
            if active_port:
                return Liability.objects.get(
                    Q(id=liability_id, user=request.user) & (Q(organization=active_port) | Q(organization__isnull=True))
                )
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
        active_port = get_active_organization(request.user, request=request)
        try:
            if active_port:
                liability = Liability.objects.get(
                    Q(id=liability_id, user=request.user) & (Q(organization=active_port) | Q(organization__isnull=True))
                )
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
