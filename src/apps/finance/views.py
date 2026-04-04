from django.shortcuts import render
from rest_framework.views import APIView
from apps.finance.serializers import PartySerializer
from rest_framework.response import Response
from rest_framework import status
from django.db import IntegrityError

from rest_framework.exceptions import ValidationError


# Create your views here.
class PartyView(APIView):
    def post(self, request):
        print("HERE I AM")
        if request.data.get("type", None) is None:
            raise ValidationError("Type is required")

        if request.data["type"] == "customer":
            request.data["is_customer"] = False
        if request.data["type"] == "supplier":
            request.data["is_supplier"] = False
        if request.data["type"] == "bank":
            request.data["is_bank"] = False

        serializer = PartySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save()
        except IntegrityError as e:
            return Response(
                {"message": f"Already Registered {str(e)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(serializer.data, status=status.HTTP_201_CREATED)
