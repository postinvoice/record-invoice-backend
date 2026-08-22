from django.shortcuts import render
from rest_framework.views import APIView
from apps.finance.serializers import PartySerializer
from apps.finance.models import Party
from rest_framework.response import Response
from rest_framework import status
from django.db import IntegrityError

from rest_framework.exceptions import ValidationError


# Create your views here.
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

        from apps.sales.port_id.models import get_active_portfolio
        active_port = get_active_portfolio(request.user)

        serializer = PartySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save(user=request.user, port=active_port)
        except IntegrityError:
            return Response(
                {"message": "Already Registered"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def get(self, request):
        from apps.sales.port_id.models import get_active_portfolio
        active_port = get_active_portfolio(request.user)
        queryset = Party.objects.filter(user=request.user, port=active_port)
        serializer = PartySerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, id):
        from apps.sales.port_id.models import get_active_portfolio
        active_port = get_active_portfolio(request.user)
        try:
            party = Party.objects.get(id=id, user=request.user, port=active_port)
        except Party.DoesNotExist:
            return Response({"detail": "Party not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = PartySerializer(party, request.data, partial=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        if id is None:
            raise ValidationError("Id is required")
        from apps.sales.port_id.models import get_active_portfolio
        active_port = get_active_portfolio(request.user)
        try:
            party = Party.objects.get(id=id, user=request.user, port=active_port)
        except Party.DoesNotExist:
            return Response({"detail": "Party not found."}, status=status.HTTP_404_NOT_FOUND)
        party.delete()
        return Response(status=status.HTTP_200_OK)
