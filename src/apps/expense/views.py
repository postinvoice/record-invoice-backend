from django.db import IntegrityError
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from apps.expense.models import Expense, Category
from apps.account.models import get_active_organization
from apps.expense.serializers import (
    ExpenseSerializer,
    CategorySerializer,
)
from datetime import datetime
from nepali_datetime import date as nepali_date


class CategoryView(APIView):
    def get(self, request):
        queryset = Category.objects.all()
        serializer = CategorySerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class ExpenseView(APIView):
    def get(self, request):
        from datetime import datetime, timedelta
        from apps.utils import parse_date_range_bs_to_ad
        
        active_port = get_active_organization(request.user, request=request)
        if not active_port:
            return Response({"detail": "x-organization-id header is required."}, status=status.HTTP_400_BAD_REQUEST)
        queryset = Expense.objects.filter(user=request.user, organization=active_port)
        
        from_date_str = request.query_params.get("from_date")
        to_date_str = request.query_params.get("to_date")
        
        from_date, to_date = parse_date_range_bs_to_ad(from_date_str, to_date_str)
        
        if from_date:
            queryset = queryset.filter(date__gte=from_date)
        else:
            from django.utils import timezone
            thirty_days_ago = timezone.now() - timedelta(days=30)
            queryset = queryset.filter(date__gte=thirty_days_ago)
            
        if to_date:
            queryset = queryset.filter(date__lte=to_date)
            
        queryset = queryset.order_by("-date")
        serializer = ExpenseSerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        from django.utils import timezone
        today_str = request.data["date"]
        current_time = timezone.localtime(timezone.now())
        date_obj = datetime.strptime(today_str, "%Y-%m-%d")
        dt_naive = datetime.combine(date_obj.date(), current_time.time())
        dt_aware = timezone.make_aware(dt_naive, timezone=current_time.tzinfo)
        date_ = dt_aware.isoformat()
        bs_date = str(nepali_date.from_datetime_date(date_obj.date()))
        title = request.data["title"]
        items = request.data["items"]
        remarks = request.data["remarks"]
        shipping_charge = request.data["shipping_charge"]

        expense = {}
        from django.db import transaction

        try:
            active_port = get_active_organization(request.user, request=request)
            if not active_port:
                return Response({"detail": "x-organization-id header is required."}, status=status.HTTP_400_BAD_REQUEST)
            with transaction.atomic():
                for item in items:
                    item_price = float(
                        item.get("price")
                        or item.get("row_total")
                        or item.get("total_amount")
                        or 0
                    )
                    expense = {
                        **item,
                        "price": item_price,
                        "user": request.user.id,  # Dictionary ho, So, id is required
                        "organization": active_port.id,   # Organization id is required
                        "date": date_,
                        "bs_date": bs_date,
                        "title": title,
                        "items": item,
                        "remarks": remarks,
                        "shipping_charge": shipping_charge,
                        "total_amount": item_price,
                    }
                    serializer = ExpenseSerializer(data=expense)
                    serializer.is_valid(raise_exception=True)
                    try:
                        serializer.save()
                    except IntegrityError as e:
                        raise ValidationError({"detail": f"{e}"})
        except ValidationError as e:
            return Response({"error": "ValidationError", "detail": e.detail}, status=status.HTTP_400_BAD_REQUEST)
        except IntegrityError as e:
            return Response({"error": "IntegrityError", "detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        return Response("Expense Created", status=status.HTTP_201_CREATED)

    def patch(self, request, pk):
        if pk is None:
            raise ValidationError("Expense Id is required")
        active_port = get_active_organization(request.user, request=request)
        if not active_port:
            return Response({"detail": "x-organization-id header is required."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            expense = Expense.objects.get(id=pk, user=request.user, organization=active_port)
        except Expense.DoesNotExist:
            return Response({"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND)
        if "price" in request.data:
            request.data["total_amount"] = request.data["price"]
        elif "row_total" in request.data:
            request.data["price"] = request.data["row_total"]
            request.data["total_amount"] = request.data["row_total"]
        elif "total_amount" in request.data:
            request.data["price"] = request.data["total_amount"]
        serializer = ExpenseSerializer(expense, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        if pk is None:
            raise ValidationError("Expense Id is required")

        active_port = get_active_organization(request.user, request=request)
        if not active_port:
            return Response({"detail": "x-organization-id header is required."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            expense = Expense.objects.get(id=pk, user=request.user, organization=active_port)
        except Expense.DoesNotExist:
            return Response({"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND)
        expense.delete()
        return Response(status=status.HTTP_200_OK)
