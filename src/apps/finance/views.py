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

        request.data["user"] = request.user
        if request.data["type"] == "customer":
            request.data["is_customer"] = False
        if request.data["type"] == "supplier":
            request.data["is_supplier"] = False
        if request.data["type"] == "bank":
            request.data["is_bank"] = False

        serializer = PartySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save(user=request.user)
        except IntegrityError:
            return Response(
                {"message": "Already Registered"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def get(self, request):
        queryset = Party.objects.filter(user=request.user)
        serializer = PartySerializer(queryset, many=True)
        serializer.is_valid(raise_exception=True)

        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, id):
        party = Party.objects.get(id=id, user=request.user)
        serializer = PartySerializer(party, request.data, partial=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, id):
        if id is None:
            raise ValidationError("Id is required")
        party = Party.objects.get(id=id, user=request.user)
        party.delete()
        return Response(status=status.HTTP_200_OK)
