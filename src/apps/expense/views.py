from django.db import IntegrityError
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from apps.expense.models import Expense, Category
from apps.expense.serializers import (
    ExpenseSerializer,
    CategorySerializer,
)
from datetime import datetime
from datetime_nepali import date as nepali_date


class CategoryView(APIView):
    def get(self, request):
        queryset = Category.objects.all()
        serializer = CategorySerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class ExpenseView(APIView):
    def get(self, request):
        queryset = Expense.objects.filter(user=request.user)
        serializer = ExpenseSerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        today_str = request.data["date"]
        now = datetime.now().time().strftime("%H:%M:%S")
        date_ = f"{today_str}T{now}"
        date_obj = datetime.strptime(today_str, "%Y-%m-%d")
        bs_date = str(nepali_date.from_datetime_date(date_obj.date()))
        title = request.data["title"]
        items = request.data["items"]
        remarks = request.data["remarks"]
        shipping_charge = request.data["shipping_charge"]

        expense = {}

        for item in items:
            expense = {
                **item,
                "user": request.user.id,  # Dictionay ho, So, id is required
                "date": date_,
                "bs_date": bs_date,
                "title": title,
                "items": item,
                "remarks": remarks,
                "shipping_charge": shipping_charge,
                "total_amount": item["row_total"],
            }
            serializer = ExpenseSerializer(data=expense)
            serializer.is_valid(raise_exception=True)
            try:
                serializer.save()
            except IntegrityError as e:
                raise ValidationError({"detail": "Item already Exist"})

        return Response("Expense Created", status=status.HTTP_201_CREATED)

    def patch(self, request, pk):
        if pk is None:
            raise ValidationError("Expense Id is required")
        expense = Expense.objects.get(id=pk)
        serializer = ExpenseSerializer(expense, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        if pk is None:
            raise ValidationError("Expense Id is required")
        password = request.query_params.get("password")

        if not password:
            raise ValidationError("Password is required")
        if not request.user.check_password(password):
            raise ValidationError("Wrong Password")

        expense = Expense.objects.get(id=pk)
        expense.delete()
        return Response(status=status.HTTP_200_OK)
