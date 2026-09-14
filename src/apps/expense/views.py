from datetime import datetime
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from nepali_datetime import date as nepali_date
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.account.models import get_active_organization
from apps.expense.models import Category, Expense
from apps.expense.serializers import (
    CategorySerializer,
    ExpenseSerializer,
)


def parse_date_value(date_val):
    if not date_val:
        now = timezone.localtime(timezone.now())
        return now, str(nepali_date.from_datetime_date(now.date()))

    if isinstance(date_val, datetime):
        if timezone.is_naive(date_val):
            date_val = timezone.make_aware(date_val)
        return date_val, str(nepali_date.from_datetime_date(date_val.date()))

    if isinstance(date_val, str):
        date_str = date_val.strip()
        dt = parse_datetime(date_str)
        if dt is not None:
            if timezone.is_naive(dt):
                dt = timezone.make_aware(dt)
            return dt, str(nepali_date.from_datetime_date(dt.date()))

        d = parse_date(date_str)
        if d is not None:
            current_time = timezone.localtime(timezone.now()).time()
            dt_naive = datetime.combine(d, current_time)
            dt_aware = timezone.make_aware(dt_naive)
            return dt_aware, str(nepali_date.from_datetime_date(d))

    now = timezone.localtime(timezone.now())
    return now, str(nepali_date.from_datetime_date(now.date()))


def resolve_category_id(item):
    cat_val = item.get("category")
    cat_name = item.get("category_name")

    if isinstance(cat_val, dict):
        if "id" in cat_val and Category.objects.filter(id=cat_val["id"]).exists():
            return cat_val["id"]
        cat_name = cat_val.get("name") or cat_name
        cat_val = None

    if cat_val is not None and not isinstance(cat_val, (dict, list)):
        try:
            cat_id = int(cat_val)
            if Category.objects.filter(id=cat_id).exists():
                return cat_id
        except (ValueError, TypeError):
            if isinstance(cat_val, str) and not cat_name:
                cat_name = cat_val

    if cat_name and isinstance(cat_name, str):
        cat_obj = Category.objects.filter(name__iexact=cat_name.strip()).first()
        if cat_obj:
            return cat_obj.id
        cat_type = item.get("category_type") or "General"
        new_cat = Category.objects.create(
            name=cat_name.strip(),
            description=cat_name.strip(),
            category_type=cat_type,
        )
        return new_cat.id

    default_cat = Category.objects.first()
    if default_cat:
        return default_cat.id

    new_cat = Category.objects.create(
        name="General", description="General Expense", category_type="General"
    )
    return new_cat.id


class CategoryView(APIView):
    def get(self, request):
        queryset = Category.objects.all()
        serializer = CategorySerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class ExpenseView(APIView):
    def get(self, request):
        from datetime import datetime, timedelta
        from apps.utils import parse_date_range_bs_to_ad
        
        active_org = get_active_organization(request.user, request=request)
        if active_org:
            queryset = Expense.objects.filter(organization=active_org)
        else:
            queryset = Expense.objects.filter(user=request.user)
        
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
        active_org = get_active_organization(request.user, request=request)

        raw_data = request.data
        items_list = []
        top_level_title = ""
        top_level_remarks = ""
        top_level_shipping = 0
        top_level_date = None

        if isinstance(raw_data, list):
            items_list = raw_data
        elif isinstance(raw_data, dict):
            top_level_title = raw_data.get("title") or ""
            top_level_remarks = raw_data.get("remarks") or ""
            top_level_shipping = raw_data.get("shipping_charge") or 0
            top_level_date = raw_data.get("date")

            if "items" in raw_data and isinstance(raw_data["items"], list):
                items_list = raw_data["items"]
            elif "expenses" in raw_data and isinstance(raw_data["expenses"], list):
                items_list = raw_data["expenses"]
            elif "data" in raw_data and isinstance(raw_data["data"], list):
                items_list = raw_data["data"]
            else:
                items_list = [raw_data]

        expense_instances = []

        try:
            with transaction.atomic():
                for item in items_list:
                    if not isinstance(item, dict):
                        continue

                    item_date_val = item.get("date") or top_level_date
                    dt_aware, bs_date = parse_date_value(item_date_val)

                    name = item.get("name") or item.get("title") or top_level_title or "Expense"
                    title = item.get("title") or top_level_title or name
                    remarks = (
                        item.get("remarks")
                        if item.get("remarks") is not None
                        else top_level_remarks
                    )
                    shipping_charge = (
                        item.get("shipping_charge")
                        if item.get("shipping_charge") is not None
                        else top_level_shipping
                    )

                    item_price = float(
                        item.get("price")
                        or item.get("row_total")
                        or item.get("total_amount")
                        or 0
                    )

                    cat_id = resolve_category_id(item)

                    expense_instance = Expense(
                        name=name,
                        price=item_price,
                        total_amount=item_price,
                        user=request.user,
                        organization=active_org,
                        date=dt_aware,
                        bs_date=bs_date,
                        title=title,
                        remarks=remarks,
                        shipping_charge=str(shipping_charge) if shipping_charge is not None else "0",
                        category_id=cat_id,
                        description=item.get("description") or "",
                    )
                    expense_instances.append(expense_instance)

                if expense_instances:
                    created_objs = Expense.objects.bulk_create(expense_instances)
                    serialized_data = ExpenseSerializer(created_objs, many=True).data
                    return Response(
                        serialized_data if len(serialized_data) > 1 else (serialized_data[0] if serialized_data else "Expense Created"),
                        status=status.HTTP_201_CREATED,
                    )
                else:
                    return Response("No valid expense items provided.", status=status.HTTP_400_BAD_REQUEST)

        except ValidationError as e:
            return Response(
                {"error": "ValidationError", "detail": e.detail},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except IntegrityError as e:
            return Response(
                {"error": "IntegrityError", "detail": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            created_expenses
            if len(created_expenses) > 1
            else (created_expenses[0] if created_expenses else "Expense Created"),
            status=status.HTTP_201_CREATED,
        )

    def patch(self, request, pk):
        if pk is None:
            raise ValidationError("Expense Id is required")
        active_org = get_active_organization(request.user, request=request)
        try:
            if active_org:
                expense = Expense.objects.get(id=pk, organization=active_org)
            else:
                expense = Expense.objects.get(id=pk, user=request.user)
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

        active_org = get_active_organization(request.user, request=request)
        try:
            if active_org:
                expense = Expense.objects.get(id=pk, organization=active_org)
            else:
                expense = Expense.objects.get(id=pk, user=request.user)
        except Expense.DoesNotExist:
            return Response({"detail": "Expense not found."}, status=status.HTTP_404_NOT_FOUND)
        expense.delete()
        return Response(status=status.HTTP_200_OK)
